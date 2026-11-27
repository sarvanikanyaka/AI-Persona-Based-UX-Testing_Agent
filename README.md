# Fieldtest: persona-based UX testing agent

Fieldtest sends personas (a first-time shopper, an older adult, a low-vision user, a non-native English speaker and an impatient keyboard-only user) through real journeys in a real browser. It records where each one struggles and explains why. It also checks accessibility and produces a prioritised findings report that a UX or QA lead reviews and signs off.

## Run it (Windows, macOS or Linux, Python 3.10+)

```bash
cd fieldtest
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m playwright install chromium
python run.py
```

Open **http://127.0.0.1:8000**.

### Optional: save the product photos for offline use
The demo shop loads its product photos from Unsplash. To keep them working without internet during the presentation, run this once while online:

```
.venv\Scripts\python download_photos.py
```

If a photo can't load, the shop shows a plain placeholder with the brand name instead.

## What makes it different

| Feature | What it shows the judges |
|---|---|
| **Fix Simulator** | Every finding comes with a code fix. One click applies the front-end fixes live in the browser and re-runs every persona, so you can see the fix works before anyone writes it. It also uncovers hidden problems: once the keyboard blocker is fixed, Dev gets further and hits the next issue on the payment step. |
| **See it through their eyes** | In the replay, view each screenshot with low-vision blur, cataract haze, red-green or blue-yellow colour blindness, or no colour. |
| **UX score from 0 to 100 with a grade** | One number per run, journey and persona. Demo: v1 scores 61 (D), the fix simulation 83 (B), v2 100 (A). |
| **Live agent view** | Watch the persona's browser and thoughts while the run happens. Tick *Presentation pace* to slow it down for an audience. |
| **Persona builder** | Type "a 72-year-old on a phone with shaky hands who reads Hindi first" and get a phone-sized, touch-target-sensitive, jargon-sensitive persona. |
| **CI quality gate** | `python -m fieldtest.ci --fail-on high` fails a build on serious UX issues and writes JUnit XML and a Markdown PR summary. A GitHub Actions example is in `.github/workflows/ux-gate.yml`. |
| **Proof of accuracy** | The demo shop has 13 planted issues and an answer key, so the tool shows "13 of 13 detected" rather than asking you to trust it. |

## 4-minute demo script

1. **Runs page.** Tick *Presentation pace* and start a run on *Demo shop, version 1*. While it runs, the **live view** shows each persona's screen and what they're thinking.
2. **Result.** UX score **61 (D)**, 14 of 15 journeys completed, **13 of 13 planted issues detected** (open *Show answer key*).
3. Open the top finding, *'Continue' can't be reached with the keyboard*: what happened, the WCAG reference, the **code fix** and the evidence screenshot. Press **Accept**.
4. Click the evidence to open the **replay**. Switch to **Anita** on *Create an account* and select **Low vision** under "See it through their eyes": the "Proceed" button disappears. Switch to **Meera** on *Buy a product* and press Play: a cryptic error, then "Need help?" leads to a 404.
5. Press **Simulate fixes**. All 15 sessions run again with the fixes applied in the browser. Press **See before and after**: the score goes from 61 to 83, and the **"Hidden problem uncovered"** banner shows that Dev now gets past shipping but fails at payment, which is a server-side fix.
6. Run *version 2* and compare: **100 (A)**, 15 of 15 completed, and all 23 findings fixed.
7. **Personas → Create a persona** from a sentence, run it, and show the phone-sized replay.
8. Close with **Report** (PDF), **Export to Jira**, and the **CI gate** command in a terminal.

## Shop database

The demo shop saves everything to its own SQLite database, `data/shop.db`: customer accounts (passwords stored as salted hashes), orders (only the last 4 card digits), and support messages. Open **Shop database** in Fieldtest's top menu to see every order, account and message, including which persona created it during a test run. Version 1 orders show the hidden ₹149 convenience fee; version 2 orders don't.

## Log in, log out and one-time codes

The shop has full accounts: sign up (you're logged in straight away), log in with email and password, or log in with a **6-digit one-time code** sent by email, and log out. Codes expire after 10 minutes and allow 5 attempts. Because this is a demo running on a company laptop, the shop doesn't send real email: codes land in the **Demo inbox** at the bottom of the Shop database page. Connecting a real email service (for example SMTP or SendGrid) would only change where the message goes.

## CI quality gate

```bash
python -m fieldtest.ci                                   # bundled demo v1, fails on critical issues
python -m fieldtest.ci --demo v2 --min-score 85          # passes
python -m fieldtest.ci --url https://staging.example.com --fail-on high
```
Exit code 0 means the gate passed and 1 means it failed. It writes `fieldtest-results.xml` (JUnit) and `fieldtest-summary.md`.

## How it covers the problem statement

| Required | Where |
|---|---|
| Persona library with goals, abilities, behaviours | `fieldtest/personas.py`, **Personas** page |
| Browser automation on real journeys | Playwright: sign-up, checkout and contact form (`fieldtest/agent.py`) |
| Friction detection | Dead ends, confusing labels and jargon, too many steps, unclear errors, surprise fees, retries |
| Accessibility checks | axe-core page scans plus persona checks for contrast, missing labels, keyboard access, target size and text size |
| Screenshots and step-by-step replay | **Replay** page with the highlighted target, the persona's thoughts, Play and arrow keys |
| Prioritised findings with severity and fixes | **Findings** tab, ranked by severity, personas affected and whether anyone was blocked |
| Comparison of two versions | **Compare** page: fixed, still present, new |
| UX lead review and acceptance | Accept or reject each finding, notes, sign-off; rejected items are left out of the report and Jira export |
| Bonus: abandonment heatmap | **Abandonment heatmap** tab |
| Bonus: Jira export | CSV in Jira's import format (*System > External system import > CSV*) |

## How the agent works

Each loop, for every persona and journey:

1. **Observe:** read every interactive element with its accessible name, size, contrast and whether it can be reached by keyboard. Also read the errors, headings and fee lines.
2. **Perceive as the persona:** an older adult notices 11px text, the low-vision user notices faint text and missing labels, and the non-native speaker notices idioms and internal codes.
3. **Decide:** the rule-based planner fills forms the way that persona would and picks the right call to action.
4. **Act like the persona:** the keyboard-only user Tabs to each element and is blocked if it can't be reached. The older adult misses tiny targets. Personas retry with different input after unclear errors, look for help, and give up when their patience runs out.
5. **Record:** take a screenshot with the target highlighted, add a first-person thought, and log any issues raised.

Issues from every session are merged into findings: the same problem seen by four personas becomes one finding with four personas attached. Findings are scored by severity, the number of personas affected, and whether anyone was blocked.

## The demo shop (test target)

`/demo/v1` contains 13 planted issues, listed in `demo_shop/planted_issues.json`. `/demo/v2` is the same shop with them fixed. One real issue (heading order) is left in both versions so the comparison shows something still present.

## Project layout

```
run.py                   start the app
fieldtest/
  server.py              FastAPI routes (dashboard, API, exports)
  engine.py              runs sessions, merges and ranks findings
  agent.py               one persona x one journey in Playwright
  observe.py             in-page JavaScript: elements, contrast, errors
  personas.py            persona library
  journeys.py            journeys and test data
  rules.py               finding catalog, severity, fixes, jargon list
  report.py              heatmap, comparison, Jira CSV
  fixes.py               code fixes per finding and the in-browser Fix Simulator
  ci.py                  command-line CI quality gate
  templates/, static/    dashboard UI (axe-core bundled in static/)
demo_shop/               Trinitra AI, the demo marketplace (v1 and v2, 12 products)
  store.py               the shop's SQLite database: accounts, orders, messages
download_photos.py       saves the product photos locally for offline demos
data/                    SQLite database and screenshots (created on first run)
```

Testing another site: choose *Another URL* on the Runs page. The agent works on any sign-up, checkout or contact form it can find. The planted-issue score only appears for the demo shop.
