"""Fieldtest web app: dashboard, API and the demo shop, all on one port."""
import json
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from demo_shop.app import router as demo_router
from demo_shop import store as shop_store
from .journeys import persona_data
from . import db, engine, report
from .fixes import simulation_spec
from .personas import build_from_text, register
from .journeys import BY_ID as JOURNEYS_BY_ID, JOURNEYS
from .personas import BY_ID as PERSONAS_BY_ID, PERSONAS
from .rules import SEV_ORDER

HERE = Path(__file__).parent
ROOT = HERE.parent

app = FastAPI(title="Fieldtest")
app.include_router(demo_router)
app.mount("/static", StaticFiles(directory=str(HERE / "static")), name="static")
app.mount("/demo-static", StaticFiles(directory=str(ROOT / "demo_shop" / "static")), name="demo-static")
app.mount("/shots", StaticFiles(directory=str(db.DATA / "runs"), check_dir=False), name="shots")
(db.DATA / "runs").mkdir(parents=True, exist_ok=True)
db.init()
for _row in db.q("SELECT data FROM custom_personas ORDER BY created_at"):
    if isinstance(_row["data"], dict):
        register(_row["data"])

tpl = Jinja2Templates(directory=str(HERE / "templates"))
OUTCOME_LABEL = {"completed": "Completed", "abandoned": "Abandoned", "blocked": "Blocked", "error": "Error"}


def _dur(sec):
    sec = int(sec or 0)
    return f"{sec // 60}m {sec % 60:02d}s" if sec >= 60 else f"{sec}s"


def _when(iso):
    try:
        d = datetime.fromisoformat(iso)
        return d.strftime("%d %b, %H:%M")
    except Exception:
        return iso or ""


tpl.env.filters["dur"] = _dur
tpl.env.filters["when"] = _when
tpl.env.globals.update(grade=engine.grade, PERSONAS=PERSONAS_BY_ID, JOURNEYS=JOURNEYS_BY_ID, SEV_ORDER=SEV_ORDER, OUTCOME=OUTCOME_LABEL)


def render(request, name, **ctx):
    return tpl.TemplateResponse(request, name, {"request": request, **ctx})


def _target_label(run):
    url = run["target_url"]
    if "/demo/v1" in url:
        return "Demo shop · v1"
    if "/demo/v2" in url:
        return "Demo shop · v2"
    return url


tpl.env.filters["target"] = _target_label


# ---------------------------------------------------------------- pages
@app.get("/", response_class=HTMLResponse)
def runs_page(request: Request):
    runs = db.q("SELECT * FROM runs ORDER BY created_at DESC")
    return render(request, "runs.html", runs=runs, personas=PERSONAS, journeys=JOURNEYS, nav="runs")


@app.post("/runs")
def create_run(request: Request, target: str = Form("v1"), custom_url: str = Form(""), label: str = Form(""),
               personas: list[str] = Form([]), journeys: list[str] = Form([]),
               present: str = Form("")):
    base = str(request.base_url).rstrip("/")
    if target == "custom" and custom_url.strip():
        url, kind = custom_url.strip(), "custom"
    else:
        url, kind = f"{base}/demo/{'v2' if target == 'v2' else 'v1'}", f"demo_{target}"
    personas = [p for p in personas if p in PERSONAS_BY_ID] or [p["id"] for p in PERSONAS if not p.get("custom")]
    journeys = [j for j in journeys if j in JOURNEYS_BY_ID] or [j["id"] for j in JOURNEYS]
    run_id = engine.start_run(url, kind, personas, journeys, label=label.strip(),
                              pace=1.2 if present else 0.0)
    return RedirectResponse(f"/runs/{run_id}", status_code=303)


def _load(run_id):
    run = db.q("SELECT * FROM runs WHERE id=?", (run_id,), one=True)
    if not run:
        return None, [], []
    sessions = db.q("SELECT * FROM sessions WHERE run_id=? ORDER BY seq", (run_id,))
    findings = db.q("SELECT * FROM findings WHERE run_id=? ORDER BY seq", (run_id,))
    return run, sessions, findings


@app.get("/runs/{run_id}", response_class=HTMLResponse)
def run_page(request: Request, run_id: str, tab: str = "findings", sev: str = "", cat: str = "", persona: str = ""):
    run, sessions, findings = _load(run_id)
    if not run:
        return RedirectResponse("/", status_code=303)
    shown = [f for f in findings if (not sev or f["severity"] == sev) and (not cat or f["category"] == cat)
             and (not persona or persona in (f["personas"] or []))]
    sess_by_id = {s["id"]: s for s in sessions}
    others = [r for r in db.q("SELECT id, created_at, target_url, label, status FROM runs WHERE status='done' AND id != ? ORDER BY created_at DESC", (run_id,))]
    reviewed = sum(1 for f in findings if f["status"] != "open")
    ctx = dict(run=run, sessions=sessions, findings=findings, shown=shown, tab=tab, sev=sev, cat=cat, persona=persona,
               sess_by_id=sess_by_id, others=others, reviewed=reviewed, nav="runs",
               categories=sorted({f["category"] for f in findings}))
    if tab == "heatmap":
        ctx["heat"] = report.heatmap(sessions)
    return render(request, "run.html", **ctx)


@app.get("/runs/{run_id}/status")
def run_status(run_id: str):
    run = db.q("SELECT id, status, progress, message FROM runs WHERE id=?", (run_id,), one=True)
    done = db.q("SELECT persona_id, journey_id, outcome FROM sessions WHERE run_id=? ORDER BY seq", (run_id,))
    for d in done:
        d["persona_name"] = PERSONAS_BY_ID.get(d["persona_id"], {}).get("name", d["persona_id"])
        d["journey_name"] = JOURNEYS_BY_ID.get(d["journey_id"], {}).get("name", d["journey_id"])
    return JSONResponse({**(run or {}), "sessions": done, "live": engine.LIVE.get(run_id)})


@app.get("/runs/{run_id}/replay/{sid}", response_class=HTMLResponse)
def replay_page(request: Request, run_id: str, sid: str, step: int = 1):
    run, sessions, findings = _load(run_id)
    s = next((x for x in sessions if x["id"] == sid), None)
    if not run or not s:
        return RedirectResponse(f"/runs/{run_id}", status_code=303)
    related = [f for f in findings if any(e["session"] == sid for e in (f["evidence"] or []))]
    step_findings = {}
    for f in related:
        for e in f["evidence"]:
            if e["session"] == sid:
                step_findings.setdefault(e["step"], []).append(f)
    siblings = [x for x in sessions if x["journey_id"] == s["journey_id"]]
    return render(request, "replay.html", run=run, s=s, steps=s["steps"] or [], step=step, related=related,
                  step_findings=step_findings, siblings=siblings, nav="runs")


@app.get("/runs/{run_id}/report", response_class=HTMLResponse)
def report_page(request: Request, run_id: str):
    run, sessions, findings = _load(run_id)
    if not run:
        return RedirectResponse("/", status_code=303)
    keep = [f for f in findings if f["status"] != "rejected"]
    return render(request, "report.html", run=run, sessions=sessions, findings=keep,
                  rejected=len(findings) - len(keep), heat=report.heatmap(sessions))


@app.get("/compare", response_class=HTMLResponse)
def compare_page(request: Request, a: str = "", b: str = ""):
    runs = db.q("SELECT * FROM runs WHERE status='done' ORDER BY created_at DESC")
    data = None
    ra = rb = None
    if not a and not b:
        v1 = next((r for r in runs if "/demo/v1" in r["target_url"]), None)
        v2 = next((r for r in runs if "/demo/v2" in r["target_url"]), None)
        if v1 and v2:
            a, b = v1["id"], v2["id"]
    if a and b:
        ra, sa, fa = _load(a)
        rb, sb, fb = _load(b)
        if ra and rb:
            data = report.compare(ra, rb, fa, fb, sa, sb)
    return render(request, "compare.html", runs=runs, a=a, b=b, ra=ra, rb=rb, data=data, nav="compare")


def _who(email="", name=""):
    """Which persona (if any) created a shop record."""
    local = (email or "").split("@")[0]
    if local in PERSONAS_BY_ID:
        return PERSONAS_BY_ID[local]
    for p in PERSONAS:
        if name and persona_data(p)["name"][0].lower() == name.strip().lower():
            return p
    return None


@app.get("/shop-data", response_class=HTMLResponse)
def shop_data(request: Request, v: str = ""):
    data = {t: [r for r in shop_store.all_rows(t) if not v or r["version"] == v] for t in ("orders", "customers", "messages", "emails")}
    for r in data["orders"]:
        r["who"] = _who(name=r["name"])
    for t in ("customers", "messages"):
        for r in data[t]:
            r["who"] = _who(email=r["email"])
    revenue = sum(r["total"] for r in data["orders"])
    return render(request, "shop_data.html", nav="shop", v=v, revenue=revenue, db_path=str(shop_store.DB), **data)


@app.post("/shop-data/clear")
def shop_data_clear():
    shop_store.clear()
    return RedirectResponse("/shop-data", status_code=303)


@app.get("/personas", response_class=HTMLResponse)
def personas_page(request: Request):
    return render(request, "personas.html", personas=PERSONAS, journeys=JOURNEYS, nav="personas")


# ---------------------------------------------------------------- review + export
@app.post("/findings/{fid}/review")
async def review(fid: str, request: Request):
    body = await request.json()
    status = body.get("status")
    if status not in ("accepted", "rejected", "open"):
        return JSONResponse({"error": "bad status"}, status_code=400)
    db.update("findings", fid, status=status, note=str(body.get("note", ""))[:1000],
              reviewed_at=datetime.now().isoformat(timespec="seconds") if status != "open" else None)
    f = db.q("SELECT run_id FROM findings WHERE id=?", (fid,), one=True)
    rows = db.q("SELECT status FROM findings WHERE run_id=?", (f["run_id"],))
    return {"ok": True, "status": status, "reviewed": sum(1 for r in rows if r["status"] != "open"), "total": len(rows)}


@app.post("/runs/{run_id}/simulate")
def simulate(run_id: str):
    run, _, findings = _load(run_id)
    if not run:
        return RedirectResponse("/", status_code=303)
    spec = simulation_spec(findings)
    if not spec["rules"]:
        return RedirectResponse(f"/runs/{run_id}", status_code=303)
    label = f"Fix simulation of {run['label'] or run['id']}"
    new_id = engine.start_run(run["target_url"], run["target_kind"], run["config"]["personas"], run["config"]["journeys"],
                              label=label, patch_spec=spec, source_run=run_id,
                              pace=run["config"].get("pace") or 0.0)
    return RedirectResponse(f"/runs/{new_id}", status_code=303)


@app.post("/personas/new")
def persona_new(description: str = Form(""), name: str = Form("")):
    if description.strip():
        p = build_from_text(description, name)
        db.insert("custom_personas", {"id": p["id"], "created_at": datetime.now().isoformat(timespec="seconds"), "data": p})
        register(p)
        return RedirectResponse(f"/personas#{p['id']}", status_code=303)
    return RedirectResponse("/personas", status_code=303)


@app.post("/runs/{run_id}/signoff")
def signoff(run_id: str, reviewer: str = Form("")):
    db.update("runs", run_id, reviewer=reviewer.strip() or "UX lead", signed_off_at=datetime.now().isoformat(timespec="seconds"))
    return RedirectResponse(f"/runs/{run_id}?tab=findings", status_code=303)


@app.post("/runs/{run_id}/delete")
def delete_run(run_id: str):
    db.ex("DELETE FROM findings WHERE run_id=?", (run_id,))
    db.ex("DELETE FROM sessions WHERE run_id=?", (run_id,))
    db.ex("DELETE FROM runs WHERE id=?", (run_id,))
    return RedirectResponse("/", status_code=303)


@app.get("/runs/{run_id}/export/jira.csv")
def export_jira(request: Request, run_id: str):
    run, _, findings = _load(run_id)
    body = report.jira_csv(run, findings, str(request.base_url).rstrip("/"))
    return Response(body, media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="fieldtest-{run_id}-jira.csv"'})


@app.get("/runs/{run_id}/export/findings.json")
def export_json(run_id: str):
    run, sessions, findings = _load(run_id)
    payload = {"run": run, "findings": findings,
               "sessions": [{k: v for k, v in s.items() if k != "steps"} for s in sessions]}
    return Response(json.dumps(payload, indent=2), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="fieldtest-{run_id}.json"'})


@app.get("/healthz", response_class=PlainTextResponse)
def health():
    return "ok"
