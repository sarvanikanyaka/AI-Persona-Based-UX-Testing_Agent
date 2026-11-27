"""Views computed from stored runs: abandonment heatmap, version comparison
and Jira export."""
import csv
import io
from collections import defaultdict

from .journeys import BY_ID as JOURNEYS
from .personas import BY_ID as PERSONAS
from .rules import PERSONA_TO_AXE, SEV_ORDER


def heatmap(sessions):
    """For each journey: personas x pages, with friction counts and where people dropped off."""
    out = []
    by_j = defaultdict(list)
    for s in sessions:
        by_j[s["journey_id"]].append(s)
    for jid, ss in by_j.items():
        order = []
        for s in sorted(ss, key=lambda s: -len(s["pages"] or [])):
            for p in s["pages"] or []:
                if p not in order:
                    order.append(p)
        rows = []
        for s in ss:
            seen = defaultdict(set)
            for st in s["steps"] or []:
                for iss in st.get("issues") or []:
                    if iss["rule"] != "too_many_steps":
                        seen[st["path"]].add(PERSONA_TO_AXE.get(iss["rule"], iss["rule"]))
            counts = {k: len(v) for k, v in seen.items()}
            last = (s["pages"] or [None])[-1]
            cells = []
            for p in order:
                reached = p in (s["pages"] or [])
                cells.append({"page": p, "reached": reached, "friction": counts.get(p, 0),
                              "dropped": reached and p == last and s["outcome"] != "completed",
                              "done": reached and p == last and s["outcome"] == "completed"})
            rows.append({"persona": PERSONAS.get(s["persona_id"]), "outcome": s["outcome"], "session": s["id"], "cells": cells})
        reach = []
        for i, p in enumerate(order):
            n = sum(1 for r in rows if r["cells"][i]["reached"])
            reach.append(n)
        out.append({"journey": JOURNEYS.get(jid), "pages": order, "rows": rows, "reach": reach, "total": len(rows)})
    return out


def compare(run_a, run_b, findings_a, findings_b, sessions_a, sessions_b):
    ka = {f["fkey"]: f for f in findings_a}
    kb = {f["fkey"]: f for f in findings_b}
    resolved = [ka[k] for k in ka if k not in kb]
    new = [kb[k] for k in kb if k not in ka]
    persisting = [(ka[k], kb[k]) for k in ka if k in kb]
    sev_rank = lambda f: (SEV_ORDER.index(f["severity"]), -f["score"])
    resolved.sort(key=sev_rank)
    new.sort(key=sev_rank)
    persisting.sort(key=lambda p: sev_rank(p[1]))

    def outcomes(sessions):
        m = {}
        for s in sessions:
            m[(s["journey_id"], s["persona_id"])] = s
        return m

    oa, ob = outcomes(sessions_a), outcomes(sessions_b)
    rows = []
    for key in sorted(set(oa) | set(ob), key=lambda k: (list(JOURNEYS).index(k[0]) if k[0] in JOURNEYS else 9, k[1])):
        a, b = oa.get(key), ob.get(key)
        rows.append({"journey": JOURNEYS.get(key[0]), "persona": PERSONAS.get(key[1]),
                     "a": a, "b": b,
                     "a_steps": len(a["steps"]) if a else None, "b_steps": len(b["steps"]) if b else None})
    unmasked = []
    for r in rows:
        a, b = r["a"], r["b"]
        if a and b and a["outcome"] != "completed" and b["outcome"] != "completed" and len(b["steps"] or []) > len(a["steps"] or []):
            unmasked.append(r)
    return {"resolved": resolved, "new": new, "persisting": persisting, "rows": rows, "unmasked": unmasked}


JIRA_PRIORITY = {"critical": "Highest", "high": "High", "medium": "Medium", "low": "Low"}


def jira_csv(run, findings, base_url):
    picked = [f for f in findings if f["status"] == "accepted"] or [f for f in findings if f["status"] != "rejected"]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Summary", "Issue Type", "Priority", "Labels", "Labels", "Description"])
    for f in picked:
        personas = ", ".join(PERSONAS[p]["name"] + " (" + PERSONAS[p]["title"].lower() + ")" for p in f["personas"] if p in PERSONAS) or "Automated check"
        desc = "\n".join([
            f"*Page:* {f['page']}",
            f"*Severity:* {f['severity'].title()} (score {f['score']})",
            f"*Affected personas:* {personas}",
            f"*WCAG:* {f['wcag']}" if f["wcag"] else "",
            "",
            "h3. What happened",
            f["why"],
            "",
            "h3. Suggested fix",
            f["fix"],
            "",
            f"Evidence and replay: {base_url}/runs/{run['id']}?tab=findings#{f['id']}",
            f"Reviewer note: {f['note']}" if f.get("note") else "",
            f"Fieldtest finding {f['id']}",
        ]).strip()
        w.writerow([f["title"][:240], "Bug", JIRA_PRIORITY[f["severity"]], "ux-finding", f["category"].lower(), desc])
    return buf.getvalue()
