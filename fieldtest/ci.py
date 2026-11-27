"""CI quality gate: run the personas from a pipeline and fail the build on serious UX issues.

    python -m fieldtest.ci                         # test the bundled demo shop v1
    python -m fieldtest.ci --url https://staging.example.com --fail-on high
    python -m fieldtest.ci --demo v2 --min-score 85 --junit ux-results.xml

Exit code 0 = gate passed, 1 = gate failed. Writes JUnit XML (shown as test
results by GitHub Actions, GitLab, Jenkins and Azure DevOps) and a Markdown
summary for pull-request comments.
"""
import argparse
import os
import socket
import sys
import threading
import time
from xml.sax.saxutils import escape

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fieldtest import db, engine  # noqa: E402
from fieldtest.journeys import BY_ID as JOURNEYS, JOURNEYS as JLIST  # noqa: E402
from fieldtest.personas import BY_ID as PERSONAS, PERSONAS as PLIST  # noqa: E402
from fieldtest.rules import SEV_ORDER  # noqa: E402


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _serve_demo():
    import uvicorn
    from fieldtest.server import app
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.1)
    return f"http://127.0.0.1:{port}"


def junit(run, sessions, findings, gate_sev):
    gate = SEV_ORDER.index(gate_sev)
    cases = []
    for s in sessions:
        p, j = PERSONAS[s["persona_id"]], JOURNEYS[s["journey_id"]]
        name = escape(f"{p['name']} ({p['title']}) - {j['name']}")
        body = ""
        if s["outcome"] != "completed":
            body = f'<failure message="{escape(s["outcome"] + ": " + (s["reason"] or ""))}"/>'
        cases.append(f'    <testcase classname="journeys.{s["journey_id"]}" name="{name}" time="{s["seconds"]}">{body}</testcase>')
    for f in findings:
        failed = SEV_ORDER.index(f["severity"]) <= gate
        body = f'<failure message="{escape(f["severity"] + ": " + f["title"])}">{escape(f["why"] + chr(10) + "Fix: " + f["fix"])}</failure>' if failed else ""
        cases.append(f'    <testcase classname="findings.{escape(f["category"].lower())}" name="{escape(f["id"].split("-")[-1] + " " + f["title"] + " (" + f["page"] + ")")}">{body}</testcase>')
    failures = sum(1 for c in cases if "<failure" in c)
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n<testsuites name="Fieldtest UX gate">\n'
            f'  <testsuite name="{escape(run["target_url"])}" tests="{len(cases)}" failures="{failures}">\n'
            + "\n".join(cases) + "\n  </testsuite>\n</testsuites>\n")


def markdown(run, s, findings, passed, reasons):
    lines = [f"## Fieldtest UX gate: {'passed' if passed else 'failed'}", "",
             f"**UX score {s['score']}/100 ({s['grade']})** · {s['completed']}/{s['sessions']} journeys completed · "
             f"{s['by_severity']['critical']} critical, {s['by_severity']['high']} high, {s['by_severity']['medium']} medium", ""]
    if reasons:
        lines += ["**Why it failed**", ""] + [f"- {r}" for r in reasons] + [""]
    lines += ["| Severity | Finding | Page |", "|---|---|---|"]
    for f in findings[:15]:
        lines.append(f"| {f['severity'].title()} | {f['title']} | `{f['page']}` |")
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Fieldtest UX quality gate")
    ap.add_argument("--url", help="Site to test. Leave out to test the bundled demo shop.")
    ap.add_argument("--demo", choices=["v1", "v2"], default="v1", help="Which demo shop version to test when --url is not given")
    ap.add_argument("--personas", default="", help="Comma-separated persona ids (default: all built-in)")
    ap.add_argument("--journeys", default="", help="Comma-separated journey ids (default: all)")
    ap.add_argument("--fail-on", default="critical", choices=SEV_ORDER, help="Fail if any finding is this severe or worse")
    ap.add_argument("--min-score", type=int, default=0, help="Fail if the UX score is below this")
    ap.add_argument("--junit", default="fieldtest-results.xml")
    ap.add_argument("--summary", default="fieldtest-summary.md")
    a = ap.parse_args(argv)

    db.init()
    base = a.url
    if not base:
        base = _serve_demo() + f"/demo/{a.demo}"
    personas = [p for p in a.personas.split(",") if p in PERSONAS] or [p["id"] for p in PLIST if not p.get("custom")]
    journeys = [j for j in a.journeys.split(",") if j in JOURNEYS] or [j["id"] for j in JLIST]
    print(f"Fieldtest: {len(personas)} personas x {len(journeys)} journeys on {base}")
    run_id = engine.start_run(base, "ci", personas, journeys, label="CI gate", background=False)
    run = db.q("SELECT * FROM runs WHERE id=?", (run_id,), one=True)
    if run["status"] != "done":
        print(f"Run failed: {run['message']}")
        return 2
    sessions = db.q("SELECT * FROM sessions WHERE run_id=? ORDER BY seq", (run_id,))
    findings = db.q("SELECT * FROM findings WHERE run_id=? ORDER BY seq", (run_id,))
    s = run["summary"]
    gate = SEV_ORDER.index(a.fail_on)
    blocking = [f for f in findings if SEV_ORDER.index(f["severity"]) <= gate]
    reasons = []
    if blocking:
        reasons.append(f"{len(blocking)} finding(s) at '{a.fail_on}' severity or worse")
    if s["score"] < a.min_score:
        reasons.append(f"UX score {s['score']} is below the minimum {a.min_score}")
    passed = not reasons
    with open(a.junit, "w", encoding="utf-8") as fh:
        fh.write(junit(run, sessions, findings, a.fail_on))
    with open(a.summary, "w", encoding="utf-8") as fh:
        fh.write(markdown(run, s, findings, passed, reasons))
    print(f"UX score {s['score']} ({s['grade']}), {s['completed']}/{s['sessions']} journeys completed, {len(findings)} findings")
    for f in findings[:10]:
        print(f"  {f['severity'].upper():8} {f['title']}  [{f['page']}]")
    print(f"\nGate {'PASSED' if passed else 'FAILED'}" + ("" if passed else ": " + "; ".join(reasons)))
    print(f"Wrote {a.junit} and {a.summary}. Full report: run 'python run.py' and open run {run_id}.")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
