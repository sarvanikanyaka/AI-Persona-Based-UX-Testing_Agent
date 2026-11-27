"""Runs a test: every selected persona tries every selected journey, then all
observations are merged into a ranked list of findings."""
import json
import re
import threading
import time
import traceback
import uuid
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

from . import db
from .agent import Session
from .fixes import build_patch, init_script
from .journeys import BY_ID as JOURNEYS
from .personas import BY_ID as PERSONAS
from .rules import AXE_FIX, AXE_SEV, CATALOG, PERSONA_TO_AXE, SEV_ORDER, SEV_WEIGHT

ROOT = Path(__file__).resolve().parent.parent
AXE_JS = (Path(__file__).parent / "static" / "axe.min.js").read_text(encoding="utf-8")
PLANTED = json.loads((ROOT / "demo_shop" / "planted_issues.json").read_text(encoding="utf-8"))
AXE_TO_PERSONA = {v: k for k, v in PERSONA_TO_AXE.items()}
GROUP_BY_PAGE = {"color-contrast", "label", "target-size", "jargon", "small_text", "missing_label"}
_run_lock = threading.Lock()
LIVE = {}   # run_id -> latest step, for the live view


def log(msg):
    print(f"[fieldtest] {msg}", flush=True)


def launch_browser(pw):
    """Use Playwright's Chromium; if it isn't installed (common on locked-down
    company laptops), fall back to the Edge or Chrome already on the machine."""
    errors = []
    for channel in (None, "msedge", "chrome"):
        try:
            return pw.chromium.launch(channel=channel) if channel else pw.chromium.launch()
        except Exception as e:
            errors.append(f"{channel or 'chromium'}: {str(e).splitlines()[0]}")
    raise RuntimeError("No browser found. Run: python -m playwright install chromium  (" + " | ".join(errors) + ")")


def explain_error(url, reason):
    low = reason.lower()
    if any(k in low for k in ("http2", "err_connection", "err_empty_response", "403", "access denied", "err_blocked")):
        why = ("The site refused the automated test browser. Large public sites such as shopping sites protect themselves "
               "against automated traffic, so Fieldtest is meant for sites you own or have permission to test, "
               "like your own staging or preview environment.")
    elif "timeout" in low:
        why = "The site took too long to respond, or the company network blocked it."
    elif any(k in low for k in ("err_name_not_resolved", "err_proxy", "err_tunnel")):
        why = "The address could not be reached from this laptop. Check the URL; the company proxy may also be blocking it."
    else:
        why = "The browser could not open the site."
    return f"Could not test {url}. {why} Technical detail: {reason[:160]}"


def start_run(target_url, target_kind, persona_ids, journey_ids, label="", patch_spec=None,
              source_run=None, background=True, pace=0.0):
    run_id = datetime.now().strftime("%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4]
    db.insert("runs", {
        "id": run_id, "created_at": datetime.now().isoformat(timespec="seconds"), "label": label,
        "target_url": target_url.rstrip("/"), "target_kind": target_kind, "status": "queued", "progress": 0,
        "message": "Waiting to start",
        "brain": "Rule-based agent",
        "config": {"personas": persona_ids, "journeys": journey_ids,
                   "patch": patch_spec, "source_run": source_run, "pace": pace},
    })
    if background:
        threading.Thread(target=_execute, args=(run_id,), daemon=True).start()
    else:
        _execute(run_id)
    return run_id


def _execute(run_id):
    with _run_lock:
        run = db.q("SELECT * FROM runs WHERE id=?", (run_id,), one=True)
        cfg = run["config"]
        shot_dir = db.DATA / "runs" / run_id
        shot_dir.mkdir(parents=True, exist_ok=True)
        started = time.time()
        db.update("runs", run_id, status="running", message="Starting browser")
        try:
            plan = [(PERSONAS[p], JOURNEYS[j]) for j in cfg["journeys"] for p in cfg["personas"] if p in PERSONAS]
            patch_script = init_script(cfg["patch"]) if cfg.get("patch") else None

            def on_step(persona, journey, step):
                LIVE[run_id] = {"persona": persona["name"], "title": persona["title"], "journey": journey["name"],
                                "n": step["n"], "path": step["path"], "url": step["url"], "action": step["action"],
                                "thought": step["thought"], "shot": f"/shots/{run_id}/{step['shot']}" if step.get("shot") else None,
                                "issues": len(step.get("issues") or [])}
                if cfg.get("pace"):
                    time.sleep(cfg["pace"])
            sessions, axe_raw, axe_cache = [], [], {}
            with sync_playwright() as pw:
                browser = launch_browser(pw)
                for i, (persona, journey) in enumerate(plan):
                    db.update("runs", run_id, progress=i / len(plan),
                              message=f"{persona['name']} ({persona['title'][0].lower() + persona['title'][1:]}) is trying to {journey['name'].lower()}")
                    sid = f"{run_id}-{i:02d}"
                    s = Session(browser, persona, journey, run["target_url"], shot_dir, f"{i:02d}",
                                AXE_JS, axe_cache, log,
                                patch_script=patch_script, on_step=on_step)
                    res = s.run()
                    for iss in res["issues"]:
                        iss["session"] = sid
                    axe_raw += res["axe"]
                    db.insert("sessions", {"id": sid, "run_id": run_id, "seq": i, "persona_id": persona["id"],
                                           "journey_id": journey["id"], "outcome": res["outcome"], "reason": res["reason"],
                                           "seconds": res["seconds"], "pages": res["pages"], "steps": res["steps"]})
                    sessions.append({"id": sid, "persona": persona["id"], "journey": journey["id"], **res})
                    log(f"{persona['id']}/{journey['id']}: {res['outcome']} in {len(res['steps'])} steps")
                browser.close()
            errored = [x for x in sessions if x["outcome"] == "error"]
            if sessions and len(errored) == len(sessions):
                raise RuntimeError(explain_error(run["target_url"], errored[0]["reason"] or "unknown error"))
            db.update("runs", run_id, progress=0.97, message="Ranking findings")
            findings = aggregate(sessions, axe_raw)
            for n, f in enumerate(findings, 1):
                f.update(id=f"{run_id}-F{n:03d}", run_id=run_id, seq=n, status="open", note="")
                db.insert("findings", f)
            summary = summarize(run, sessions, findings, time.time() - started)
            db.update("runs", run_id, status="done", progress=1, message="Finished", summary=summary)
            LIVE.pop(run_id, None)
        except Exception as e:
            traceback.print_exc()
            db.update("runs", run_id, status="failed",
                      message=(str(e) if isinstance(e, RuntimeError) else f"{type(e).__name__}: {e}")[:400])


# ---------------------------------------------------------------- aggregation
def _wcag_from_tags(tags):
    out = []
    for t in tags or []:
        m = re.fullmatch(r"wcag(\d)(\d)(\d+)", t)
        if m:
            out.append(".".join(m.groups()))
    return ", ".join(out)


def aggregate(sessions, axe_raw):
    groups = {}
    blocked_by = set()
    for s in sessions:
        for iss in s["issues"]:
            if iss.get("blocking"):
                blocked_by.add((iss["rule"], iss["path"]))

    def group(key, rule, path):
        if key not in groups:
            groups[key] = {"rule": rule, "path": path, "els": [], "details": [], "plains": [], "personas": [],
                           "journeys": [], "evidence": [], "blocking": False, "sources": set(), "axe": None}
        return groups[key]

    for s in sessions:
        for iss in s["issues"]:
            rule = PERSONA_TO_AXE.get(iss["rule"], iss["rule"])
            key = (rule, iss["path"]) if rule in GROUP_BY_PAGE else (rule, iss["path"], iss["el"].lower())
            g = group(key, rule, iss["path"])
            g["sources"].add("persona")
            if iss["el"] not in g["els"]:
                g["els"].append(iss["el"])
            if iss["detail"] and iss["detail"] not in g["details"]:
                g["details"].append(iss["detail"])
            if iss["plain"] and (iss["el"], iss["plain"]) not in g["plains"]:
                g["plains"].append((iss["el"], iss["plain"]))
            if iss["persona"] not in g["personas"]:
                g["personas"].append(iss["persona"])
            if iss["journey"] not in g["journeys"]:
                g["journeys"].append(iss["journey"])
            g["blocking"] |= bool(iss.get("blocking"))
            if len(g["evidence"]) < 8:
                g["evidence"].append({"session": iss["session"], "step": iss["step"], "persona": iss["persona"]})
            g.setdefault("orig_rule", iss["rule"])
    for v in axe_raw:
        key = (v["id"], v["path"])
        g = group(key, v["id"], v["path"])
        g["sources"].add("axe")
        g["axe"] = v

    findings = []
    for key, g in groups.items():
        f = _make_finding(g)
        f["patch"] = build_patch(f)
        findings.append(f)
    findings.sort(key=lambda f: (SEV_ORDER.index(f["severity"]), -f["score"], f["title"]))
    return findings


def _fmt(tpl, **kw):
    try:
        return tpl.format(**kw)
    except Exception:
        return tpl


def _make_finding(g):
    rule, path = g["rule"], g["path"]
    axe = g["axe"]
    persona_rule = g.get("orig_rule") or AXE_TO_PERSONA.get(rule) or rule
    if "persona" in g["sources"] and rule in AXE_TO_PERSONA:
        persona_rule = AXE_TO_PERSONA[rule] if g.get("orig_rule") in (None, AXE_TO_PERSONA[rule]) else g["orig_rule"]
    cat = CATALOG.get(persona_rule) if "persona" in g["sources"] else None
    els = g["els"]
    el = els[0] if els else ""
    detail = g["details"][0] if g["details"] else ""
    nodes = []
    if axe:
        nodes = [{"target": n["target"], "html": n["html"], "summary": (n.get("summary") or "").split("\n")[0:3]} for n in axe["nodes"]]

    if rule == "jargon":
        terms = [e for e in els]
        el = ", ".join(f"{t}" for t in terms[:6]) + (f" and {len(terms) - 6} more" if len(terms) > 6 else "")
        plain = "; ".join(f"\"{t}\" → {p}" for t, p in g["plains"][:8])
        title = _fmt(cat["title"], el=el)
        why = _fmt(cat["why"], el=el)
        fix = _fmt(cat["fix"], plain=plain)
    elif cat:
        extra = f" and {len(els) - 1} more" if len(els) > 1 and rule in GROUP_BY_PAGE else ""
        if rule == "small_text":
            el = str(min(float(e) for e in els if re.fullmatch(r"[\d.]+", e)) if any(re.fullmatch(r"[\d.]+", e) for e in els) else el).rstrip("0").rstrip(".")
        if rule == "too_many_steps":
            el = str(max(int(e) for e in els))
        title = _fmt(cat["title"], el=el) + extra
        plain = g["plains"][0][1] if g["plains"] else ""
        why = _fmt(cat["why"], el=el, detail=detail, plain=plain)
        fix = _fmt(cat["fix"], el=el, plain=plain, detail=detail)
        if axe:
            why += f" The automated check ({rule}) also flagged {len(axe['nodes'])} element{'s' if len(axe['nodes']) != 1 else ''} on this page."
    else:
        title = axe["help"] if axe else rule
        first = [ln.strip().rstrip(".") for ln in (axe["nodes"][0].get("summary") or "").split("\n")[1:] if ln.strip()] if axe and axe["nodes"] else []
        why = (f"Automated accessibility check '{rule}' failed on {len(axe['nodes'])} element{'s' if len(axe['nodes']) != 1 else ''}. "
               + (first[0][0].upper() + first[0][1:] + ". " if first else "")
               + "People using screen readers, zoom or a keyboard are the ones affected.") if axe else ""
        fix = AXE_FIX.get(rule) or (f"See {axe['helpUrl']}" if axe else "")

    if cat:
        severity, category, wcag = cat["severity"], cat["category"], cat["wcag"]
    else:
        severity = AXE_SEV.get((axe or {}).get("impact") or "moderate", "medium")
        category, wcag = "Accessibility", _wcag_from_tags((axe or {}).get("tags"))
    if g["blocking"]:
        severity = "critical"
    elif len(g["personas"]) >= 4 and SEV_ORDER.index(severity) > 1:
        severity = SEV_ORDER[SEV_ORDER.index(severity) - 1]
    score = SEV_WEIGHT[severity] + 8 * len(g["personas"]) + (25 if g["blocking"] else 0) + min(len(nodes), 6)

    page = path
    if path.startswith("journey:"):
        jid = path.split(":", 1)[1]
        page = f"{JOURNEYS[jid]['name']} (whole journey)" if jid in JOURNEYS else path
    fkey = f"{rule}|{path}" + ("" if rule in GROUP_BY_PAGE or not els else f"|{els[0].lower()}")
    return {
        "fkey": fkey, "rule": rule, "source": "+".join(sorted(g["sources"])), "category": category,
        "severity": severity, "score": score, "title": title, "page": page, "element": el,
        "why": why, "fix": fix, "wcag": wcag, "personas": g["personas"], "journeys": g["journeys"],
        "evidence": g["evidence"], "nodes": nodes, "blocking": int(g["blocking"]),
    }


SESSION_PENALTY = {"critical": 25, "high": 12, "medium": 6, "low": 3}
PAGE_PENALTY = {"critical": 15, "high": 10, "medium": 5, "low": 2}


def grade(score):
    return "A" if score >= 90 else "B" if score >= 80 else "C" if score >= 70 else "D" if score >= 55 else "F"


def session_score(s):
    """100 minus the cost of what went wrong for this one persona on this one journey."""
    score = 100.0
    if s["outcome"] != "completed":
        score -= 40
    seen = set()
    for iss in s["issues"]:
        key = (iss["rule"], iss["path"])
        if key in seen:
            continue
        seen.add(key)
        sev = CATALOG.get(iss["rule"], {}).get("severity", "medium")
        score -= SESSION_PENALTY[sev]
    j = JOURNEYS.get(s["journey"])
    if j and s["outcome"] == "completed":
        screens = len([p for p in dict.fromkeys(s["pages"]) if not p.startswith("/help")])
        score -= 2 * max(0, screens - j["reasonable_pages"])
    return max(0, round(score))


def summarize(run, sessions, findings, elapsed):
    by_sev = {s: 0 for s in SEV_ORDER}
    by_cat = defaultdict(int)
    for f in findings:
        by_sev[f["severity"]] += 1
        by_cat[f["category"]] += 1
    matrix = defaultdict(dict)
    by_journey, by_persona = defaultdict(list), defaultdict(list)
    for s in sessions:
        sc = session_score(s)
        if s["outcome"] != "error":
            by_journey[s["journey"]].append(sc)
            by_persona[s["persona"]].append(sc)
        matrix[s["journey"]][s["persona"]] = {"outcome": s["outcome"], "steps": len(s["steps"]), "seconds": s["seconds"],
                                              "session": s["id"], "score": sc}
    avg = lambda xs: round(sum(xs) / len(xs)) if xs else 0
    a11y = max(0, 100 - sum(PAGE_PENALTY[f["severity"]] for f in findings if f["category"] == "Accessibility" and "persona" not in f["source"]))
    experience = avg([x for xs in by_journey.values() for x in xs])
    overall = round(0.8 * experience + 0.2 * a11y)
    done = sum(1 for s in sessions if s["outcome"] == "completed")
    planted = None
    if "/demo/v1" in run["target_url"]:
        planted = []
        for p in PLANTED:
            hit = next((f for f in findings if any(r == f["rule"] for r in p["rules"])
                        and (p["page"] == "*" or f["page"] == p["page"] or f["fkey"].split("|")[1] == p["page"])), None)
            planted.append({"id": p["id"], "title": p["title"], "found": bool(hit), "finding": hit["id"] if hit else None})
    secs = sorted(s["seconds"] for s in sessions if s["outcome"] == "completed")
    return {
        "sessions": len(sessions), "completed": done,
        "abandoned": sum(1 for s in sessions if s["outcome"] == "abandoned"),
        "blocked": sum(1 for s in sessions if s["outcome"] == "blocked"),
        "by_severity": by_sev, "by_category": dict(by_cat), "findings": len(findings),
        "a11y_rules": sum(1 for f in findings if "axe" in f["source"]),
        "matrix": matrix, "planted": planted,
        "median_seconds": secs[len(secs) // 2] if secs else 0,
        "elapsed": round(elapsed),
        "errors": sum(1 for s in sessions if s["outcome"] == "error"),
        "error_reason": next((s["reason"] for s in sessions if s["outcome"] == "error"), ""),
        "score": overall, "grade": grade(overall), "experience_score": experience, "a11y_score": a11y,
        "journey_scores": {k: avg(v) for k, v in by_journey.items()},
        "persona_scores": {k: avg(v) for k, v in by_persona.items()},
        "simulated": bool(run["config"].get("patch")),
        "browser_fixable": sum(1 for f in findings if (f.get("patch") or {}).get("kind") == "browser"),
    }
