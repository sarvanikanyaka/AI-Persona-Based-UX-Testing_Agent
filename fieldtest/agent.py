"""One persona attempting one journey in a real browser.

Each loop: observe the page -> notice problems this persona would notice ->
decide the next action with the rule-based planner -> act the way
this persona acts (keyboard only, missed clicks, retries, looking for help)
-> record a step with a screenshot and a first-person thought.
"""
import json
import re
import time
from collections import defaultdict
from urllib.parse import urlparse

from .journeys import AVOID, persona_data
from .observe import CLEAR_JS, HIGHLIGHT_JS, OBSERVE_JS, describe, name_of
from .rules import VAGUE_CTA, find_jargon, is_unclear_error

TEXTLIKE = {"text", "email", "password", "tel", "number", "search", "url", "textarea"}
FIELD_PATTERNS = [
    ("email", r"e-?mail"),
    ("confirm", r"confirm|repeat|re-?enter"),
    ("password", r"password|\bpwd\b|passcode"),
    ("card", r"card"),
    ("expiry", r"expir|\bexp\b|mm\s*/?\s*yy"),
    ("cvv", r"\bcvv\b|\bcvc\b|security code"),
    ("phone", r"phone|mobile|\btel\b"),
    ("pin", r"\bpin\b|postal|\bzip\b|postcode"),
    ("city", r"\bcity\b|town"),
    ("address", r"addr|street"),
    ("message", r"message|details|describe|comment|question"),
    ("subject", r"subject"),
    ("topic", r"topic|category|reason"),
    ("name", r"name"),
]
MAX_STEPS = 32


def norm_path(path, base_path):
    p = path
    if base_path and p.startswith(base_path):
        p = p[len(base_path):]
    p = re.sub(r"/\d+(?=/|$)", "/:id", p)
    p = p.rstrip("/") or "/"
    return p


class Session:
    def __init__(self, browser, persona, journey, base_url, shot_dir, shot_prefix, axe_js, axe_cache, log,
                 patch_script=None, on_step=None):
        self.patch_script, self.on_step = patch_script, on_step
        self.browser, self.p, self.j = browser, persona, journey
        self.cfg = persona["cfg"]
        self.base_url = base_url.rstrip("/")
        self.base_path = urlparse(self.base_url).path.rstrip("/")
        self.shot_dir, self.prefix = shot_dir, shot_prefix
        self.axe_js, self.axe_cache = axe_js, axe_cache
        self.log = log
        self.data = persona_data(persona)
        self.steps, self.issues = [], []
        self.pages = []
        self.attempts = defaultdict(int)
        self.cand = defaultdict(int)
        self.used_keys = defaultdict(set)
        self.issue_keys = set()
        self.help_tried = False
        self.fees_seen, self.saw_total = set(), False
        self.seen_paths = set()
        self.t = 0.0
        self.last = None          # last action dict
        self.last_page_url = None
        self.pending_thought = []
        self.step_issues = []
        self.stall = 0
        self.history = []
        self.axe_raw = []

    # ------------------------------------------------------------ helpers
    def _issue(self, rule, path, el, detail="", plain="", blocking=False, say=None):
        key = (rule, path, el)
        if key in self.issue_keys:
            return
        self.issue_keys.add(key)
        rec = {"rule": rule, "path": path, "el": el, "detail": detail, "plain": plain, "blocking": blocking,
               "persona": self.p["id"], "journey": self.j["id"], "step": len(self.steps) + 1}
        self.issues.append(rec)
        self.step_issues.append(rec)
        self.t += 6 * (self.cfg["seconds"] / 8)
        if say:
            self.pending_thought.append(say)

    def _observe(self):
        try:
            self.page.wait_for_load_state("domcontentloaded", timeout=8000)
        except Exception:
            pass
        return self.page.evaluate(OBSERVE_JS)

    def _shot(self, highlight=None):
        n = len(self.steps) + 1
        fname = f"{self.prefix}_{n:02d}.jpg"
        try:
            self.page.evaluate(HIGHLIGHT_JS, highlight)
            if highlight is not None:
                time.sleep(0.05)
            self.page.screenshot(path=str(self.shot_dir / fname), type="jpeg", quality=72)
            self.page.evaluate(CLEAR_JS)
        except Exception as e:
            self.log(f"screenshot failed: {e}")
            return None
        return fname

    def _record(self, obs, kind, action, highlight=None, thought=None, ops=None, pre=None):
        shot = self._shot(highlight)
        say = " ".join((pre or []) + ([thought] if thought else []) + self.pending_thought).strip()
        self.steps.append({
            "n": len(self.steps) + 1, "path": norm_path(obs["path"], self.base_path), "url": obs["url"],
            "title": obs["title"], "shot": shot, "kind": kind, "action": action, "thought": say,
            "issues": [{"rule": i["rule"], "el": i["el"]} for i in self.step_issues],
            "t": round(self.t), "ops": ops or [],
        })
        self.pending_thought, self.step_issues = [], []
        self._emit()

    # ------------------------------------------------------------ voice
    def voice(self, key, **kw):
        pid = self.p.get("voice", self.p["id"])
        V = {
            "unclear_error": {
                "first_time": "The page says \"{msg}\". I don't know what I did wrong.",
                "elderly": "\"{msg}\". That looks like a system fault. Did I break something?",
                "non_native": "\"{msg}\". I read it twice, but it doesn't tell me what to change.",
                "low_vision": "An error appeared: \"{msg}\". It doesn't say which field is wrong, so I check them all again.",
                "power_user": "\"{msg}\"? Which field? I have to guess.",
            },
            "keyboard_blocked": "I press Tab, but focus skips right past '{el}'. Without a mouse there's no way forward, so I'm leaving.",
            "dead_end": "I clicked '{el}' hoping for help, but got an error page instead. I have to find my own way back.",
            "small_target": {
                "elderly": "The {el} is tiny. I missed it with the trackpad the first time and had to try again.",
                "_": "The {el} is very small. It took two tries to hit it.",
            },
            "low_contrast": {
                "low_vision": "I can barely read '{el}'. It's light grey on grey, so I zoom in further to make it out.",
                "_": "'{el}' is very faint. I have to lean in to read it.",
            },
            "missing_label": "These fields only have hint text inside them. Once I start typing it disappears, and at this zoom I lose track of which box is which.",
            "jargon": {
                "non_native": "'{terms}'. I'm not sure what this means. I guess and carry on.",
                "first_time": "'{terms}' sounds technical. I hope I'm in the right place.",
                "elderly": "'{terms}'. I don't know these words. I'll go slowly.",
                "_": "'{terms}' is unclear.",
            },
            "small_text": {
                "elderly": "The writing here is very small ({px}px). I lean in close to read it.",
                "low_vision": "Even at 200% the text is tiny ({px}px). I need to zoom in again.",
                "_": "The text is small ({px}px).",
            },
            "vague_cta": "The button just says '{el}'. I can't tell what happens next, but I press it and hope.",
            "hidden_fee": {
                "first_time": "Wait, a {el}? That wasn't in my cart. Now I'm not sure I trust this shop.",
                "elderly": "There's a {el} that wasn't there before. Why am I paying extra?",
                "_": "A {el} has appeared that I didn't see earlier.",
            },
            "too_many": "This is screen {n} and I'm still not done. Too slow, I'm out.",
            "patience": "That's {n} failed attempts on this page. I give up.",
        }
        tpl = V[key]
        if isinstance(tpl, dict):
            tpl = tpl.get(pid) or tpl.get("_")
            if tpl is None:
                return None
        return self._touch(tpl.format(**kw))

    def _touch(self, text):
        if self.p["viewport"][0] >= 500 or not text:
            return text
        for a, b in (("move the pointer to", "reach for"), ("' and click", "' and tap it"), ("with the trackpad", "with my finger"),
                     ("and click it", "and tap it"), ("I lean in close", "I hold the phone closer")):
            text = text.replace(a, b)
        return text

    # ------------------------------------------------------------ perception
    def perceive(self, obs, path):
        cfg = self.cfg
        first_visit = path not in self.seen_paths
        self.seen_paths.add(path)
        # accessibility scan, once per page per run
        if path not in self.axe_cache:
            self.axe_cache[path] = True
            self._run_axe(path)
        if first_visit:
            if cfg["min_font"] >= 14 and obs["tiny"]:
                px = min(t["px"] for t in obs["tiny"])
                if px < cfg["min_font"] - 1:
                    self._issue("small_text", path, f"{px:g}", detail=obs["tiny"][0]["text"],
                                say=self.voice("small_text", px=f"{px:g}"))
            if cfg["min_contrast"] >= 4.5 and obs["faint"]:
                worst = min(obs["faint"], key=lambda f: f["contrast"])
                if worst["contrast"] < 4.5:
                    self._issue("low_contrast", path, worst["text"][:40], detail=f"{worst['contrast']}:1",
                                say=self.voice("low_contrast", el=worst["text"][:40]))
            if cfg["label_dependent"]:
                unlabeled = [e for e in obs["elements"] if not e["inNav"] and e["role"] in TEXTLIKE | {"select"} and not e["label"]]
                if unlabeled:
                    names = ", ".join(sorted({e["placeholder"] or e["name"] for e in unlabeled}))
                    self._issue("missing_label", path, "form fields", detail=names, say=self.voice("missing_label"))
        if cfg["jargon_sensitive"]:
            text = " ".join(obs["headings"] + obs["errors"] + [name_of(e) for e in obs["elements"] if not e["inNav"]]
                            + [o["text"] for e in obs["elements"] for o in e["options"]] + [obs["body"][:1200]])
            hits = find_jargon(text)
            new = [h for h in hits if ("jargon", path, h[0]) not in self.issue_keys]
            if new:
                for term, plain in new:
                    self._issue("jargon", path, term, plain=plain)
                say = self.voice("jargon", terms="', '".join(t for t, _ in new[:3]))
                if say:
                    self.pending_thought.append(say)
        # surprise costs
        for fee in obs["fees"]:
            label = re.split(r"(₹|\$|Rs\.?|INR)", fee)[0].strip() or fee
            if label in self.fees_seen:
                continue
            self.fees_seen.add(label)
            if self.saw_total:
                self._issue("hidden_fee", path, label, detail=fee,
                            say=self.voice("hidden_fee", el=label.lower()) if cfg["cost_sensitive"] else None)
        if re.search(r"\b(sub)?total\b", obs["body"], re.I):
            self.saw_total = True

    def _run_axe(self, path):
        try:
            self.page.evaluate(CLEAR_JS)
            if not self.page.evaluate("() => !!window.axe"):
                self.page.add_script_tag(content=self.axe_js)
            res = self.page.evaluate("""async () => {
                const r = await axe.run(document, {resultTypes: ['violations'],
                  runOnly: {type: 'tag', values: ['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22aa','best-practice']}});
                return r.violations.map(v => ({id: v.id, impact: v.impact, help: v.help, helpUrl: v.helpUrl, tags: v.tags,
                  nodes: v.nodes.slice(0, 6).map(n => ({target: n.target.join(' '), html: n.html.slice(0, 160), summary: n.failureSummary}))}));
            }""")
            for v in res:
                self.axe_raw.append({"path": path, **v})
        except Exception as e:
            self.log(f"axe failed on {path}: {e}")

    # ------------------------------------------------------------ deciding
    def semantic(self, el):
        hay = " ".join([el["label"], el["placeholder"], el["name"], el["id"]]).lower()
        for key, pat in FIELD_PATTERNS:
            if re.search(pat, hay):
                return key
        return None

    def value_for(self, key, obs):
        cands = self.data.get(key, [""])
        if key in ("password", "confirm") and re.search(r"symbol|special character", obs["body"], re.I):
            strong = [c for c in cands if re.search(r"[^A-Za-z0-9]", c)]
            if strong:
                return strong[0]
        return cands[min(self.cand[key], len(cands) - 1)]

    def plan_rules(self, obs, path):
        els = obs["elements"]
        ops = []
        for el in els:
            if el["inNav"]:
                continue
            if el["role"] in TEXTLIKE:
                key = self.semantic(el)
                if not key:
                    continue
                val = self.value_for(key, obs)
                if el["value"] != val:
                    ops.append({"op": "fill", "idx": el["idx"], "value": val, "field": name_of(el), "key": key})
            elif el["role"] == "select" and not el["value"]:
                key = self.semantic(el) or "topic"
                want = self.data.get(key, [])
                opts = [o for o in el["options"] if o["value"]]
                pick = None
                for w in want:
                    pick = next((o for o in opts if w.lower() in o["text"].lower()), None)
                    if pick:
                        break
                pick = pick or (opts[0] if opts else None)
                if pick:
                    ops.append({"op": "select", "idx": el["idx"], "value": pick["value"], "text": pick["text"], "field": name_of(el), "key": key})
            elif el["role"] == "checkbox" and not el["checked"] and el["inForm"]:
                ops.append({"op": "check", "idx": el["idx"], "field": name_of(el) or "checkbox"})
        radios = defaultdict(list)
        for el in els:
            if el["role"] == "radio" and not el["inNav"]:
                radios[el["group"]].append(el)
        for g, items in radios.items():
            if not any(e["checked"] for e in items):
                ops.append({"op": "check", "idx": items[0]["idx"], "field": name_of(items[0])})
        if ops:
            return {"kind": "fill", "ops": ops}
        target = self.choose_cta(obs)
        if target is None:
            return None
        return {"kind": "click", "ops": [{"op": "click", "idx": target["idx"], "field": name_of(target)}]}

    def choose_cta(self, obs, allow_help=False):
        els = obs["elements"]
        here = obs["path"].rstrip("/")

        def label(e):
            return (e["text"] or e["label"] or e["value"] or "").lower().strip()

        def avoid(e):
            t = label(e)
            if not allow_help and any(a in t for a in AVOID):
                return True
            if e["href"] and urlparse(e["href"]).path.rstrip("/") == here:
                return True
            return e["role"] in TEXTLIKE | {"select", "checkbox", "radio"}

        cands = [e for e in els if not avoid(e)]
        main = [e for e in cands if not e["inNav"]]
        for kw in self.j["cta"]:
            for e in main:
                if label(e).startswith(kw) or label(e) == kw:
                    return e
        for kw in self.j["entry"]:
            for e in cands:
                if label(e).startswith(kw) or (len(kw) > 4 and kw in label(e)):
                    return e
        for kw in self.j["cta"]:
            for e in main:
                if kw in label(e):
                    return e
        subs = [e for e in main if e["submit"] or e["role"] == "clickable"]
        return subs[0] if subs else None

    # ------------------------------------------------------------ acting
    def _loc(self, idx):
        return self.page.locator(f'[data-ft-idx="{idx}"]').first

    def _tab_to(self, idx, limit=70):
        self.page.evaluate("() => { if (document.activeElement) document.activeElement.blur(); window.scrollTo(0, 0); }")
        for n in range(1, limit + 1):
            self.page.keyboard.press("Tab")
            cur = self.page.evaluate("() => document.activeElement && document.activeElement.getAttribute('data-ft-idx')")
            if cur == str(idx):
                return n
        return None

    def act(self, plan, obs, path):
        """Returns False if the persona is blocked."""
        by_idx = {e["idx"]: e for e in obs["elements"]}
        kb = self.cfg["keyboard_only"]
        for op in plan["ops"]:
            el = by_idx[op["idx"]]
            loc = self._loc(op["idx"])
            nm = name_of(el)
            self.t += self.cfg["seconds"] * (0.5 if op["op"] != "click" else 1)
            if kb:
                if not el["focusable"] or self._tab_to(op["idx"]) is None:
                    self._issue("keyboard_blocked", path, nm, blocking=True, say=self.voice("keyboard_blocked", el=nm))
                    return False
            else:
                tgt = min(el["w"], el["h"])
                if op["op"] in ("click", "check") and el["tag"] != "a" and tgt < self.cfg["min_target"] and not (el["label"] and el["role"] in ("checkbox", "radio")):
                    kind = "checkbox" if el["role"] == "checkbox" else f"'{nm}' control"
                    if el["role"] in ("checkbox", "radio") and not el["label"]:
                        nm = f"{nm.capitalize()} {el['role']}"
                    self._issue("small_target", path, nm, detail=f"{el['w']} x {el['h']}px",
                                say=self.voice("small_target", el=kind))
                if op["op"] == "click" and el["contrast"] < self.cfg["min_contrast"] and el["text"]:
                    self._issue("low_contrast", path, nm, detail=f"{el['contrast']}:1", say=self.voice("low_contrast", el=nm))
            if op["op"] == "click" and nm.lower() in VAGUE_CTA and self.cfg["jargon_sensitive"]:
                self._issue("vague_cta", path, nm, say=self.voice("vague_cta", el=nm))
            try:
                if op["op"] == "fill":
                    loc.fill(op["value"], timeout=5000)
                elif op["op"] == "select":
                    loc.select_option(op["value"], timeout=5000)
                elif op["op"] == "check":
                    if kb:
                        self.page.keyboard.press("Space")
                    else:
                        loc.check(timeout=5000, force=True)
                elif op["op"] == "click":
                    if kb:
                        self.page.keyboard.press("Enter")
                    else:
                        loc.click(timeout=5000)
                    try:
                        self.page.wait_for_load_state("domcontentloaded", timeout=8000)
                    except Exception:
                        pass
                    time.sleep(0.15)
            except Exception as e:
                self.log(f"{self.p['id']}/{self.j['id']}: action failed {op}: {e}")
        return True

    def _describe_plan(self, plan):
        if plan["kind"] == "fill":
            parts = []
            for o in plan["ops"]:
                if o["op"] == "fill":
                    v = "•" * 8 if o.get("key") in ("password", "confirm") or "password" in o["field"].lower() else o["value"]
                    parts.append(f"{o['field']}: {v}")
                elif o["op"] == "select":
                    parts.append(f"{o['field']}: {o['text']}")
                else:
                    parts.append(f"ticked {o['field']}")
            return "Filled " + "; ".join(parts)
        return f"Clicked '{plan['ops'][0]['field']}'"

    def _rule_thought(self, plan, entering):
        pid = self.p.get("voice", self.p["id"])
        if plan["kind"] == "fill":
            n = len(plan["ops"])
            return {"first_time": f"I fill in the {n} field{'s' if n > 1 else ''} carefully and read each one twice.",
                    "elderly": f"I type slowly into the {n} field{'s' if n > 1 else ''}, checking each one.",
                    "low_vision": f"Zoomed in, I fill the {n} field{'s' if n > 1 else ''} one at a time.",
                    "non_native": f"I fill in the {n} field{'s' if n > 1 else ''}.",
                    "power_user": "Tab, type, Tab, type."}.get(pid, f"I fill in the {n} field{'s' if n > 1 else ''}.")
        nm = plan["ops"][0]["field"]
        return self._touch(self._click_thought(pid, nm, entering))

    def _click_thought(self, pid, nm, entering):
        if entering:
            return f"I'm looking for a way to {self.j['name'].lower()}. '{nm}' looks like the right place."
        return {"first_time": f"I think '{nm}' is the next step, so I press it.",
                "elderly": f"I move the pointer to '{nm}' and click.",
                "low_vision": f"I find '{nm}' and click it.",
                "non_native": f"I press '{nm}'.",
                "power_user": f"Enter on '{nm}'."}.get(pid, f"I press '{nm}'.")

    # ------------------------------------------------------------ main loop
    def run(self):
        vw, vh = self.p["viewport"]
        ctx = self.browser.new_context(viewport={"width": vw, "height": vh}, device_scale_factor=self.p.get("scale", 1),
                                       is_mobile=vw < 500, has_touch=vw < 500)
        if self.patch_script:
            ctx.add_init_script(script=self.patch_script)
        self.page = ctx.new_page()
        outcome, reason = "abandoned", "Ran out of steps"
        try:
            self.page.goto(self.base_url + "/", wait_until="domcontentloaded")
            for _ in range(MAX_STEPS):
                obs = self._observe()
                path = norm_path(obs["path"], self.base_path)
                if not self.pages or self.pages[-1] != path:
                    self.pages.append(path)
                # success?
                low = (obs["body"] + " " + " ".join(obs["headings"])).lower()
                if any(obs["path"].rstrip("/").endswith(s) for s in self.j["success_url"]) or any(s in low for s in self.j["success_text"]):
                    screens = len([p for p in dict.fromkeys(self.pages) if not p.startswith("/help")])
                    if screens > self.j["reasonable_pages"]:
                        self._issue("too_many_steps", f"journey:{self.j['id']}", str(screens), detail=" > ".join(dict.fromkeys(self.pages)))
                    self._record(obs, "end", "Reached the goal", thought=f"Done. That took {screens} screens and about {self._fmt(self.t)}.")
                    outcome, reason = "completed", ""
                    break
                # dead end?
                title_bits = (obs["title"] + " " + " ".join(obs["headings"])).lower()
                if re.search(r"\b404\b|not found", title_bits) or obs["elementCount"] == 0:
                    src = self.last["path"] if self.last else path
                    el = self.last["name"] if self.last else path
                    self._issue("dead_end", src, el, detail=obs["url"], say=self.voice("dead_end", el=el))
                    self._record(obs, "deadend", "Landed on an error page")
                    self.last = None
                    if self.last_page_url:
                        self.page.goto(self.last_page_url, wait_until="domcontentloaded")
                        continue
                    outcome, reason = "abandoned", "Dead end"
                    break
                # a help page we went to on purpose: read it and go back
                if self.last and self.last.get("help") and self.last_page_url:
                    self._record(obs, "read", "Read the help page", thought="I read the help page and go back to where I was.")
                    self.page.goto(self.last_page_url, wait_until="domcontentloaded")
                    self.last = None
                    continue
                self.perceive(obs, path)
                # did the last submit fail on this same page?
                if self.last and self.last["kind"] == "click" and self.last["path"] == path and obs["errors"]:
                    self.attempts[path] += 1
                    if self.attempts[path] >= 2:
                        self.pending_thought.append(f"Another error, attempt {self.attempts[path]}. I try entering it differently.")
                    for msg in obs["errors"]:
                        if is_unclear_error(msg):
                            self._issue("unclear_error", path, msg[:90], say=self.voice("unclear_error", msg=msg[:90].rstrip(".")))
                    for key in self.used_keys[path]:
                        if self.cand[key] < len(self.data.get(key, [])) - 1:
                            self.cand[key] += 1
                    if self.attempts[path] > self.cfg["patience"]:
                        self.pending_thought.append(self.voice("patience", n=self.attempts[path]))
                        self._record(obs, "end", "Gave up")
                        outcome, reason = "abandoned", f"Gave up after {self.attempts[path]} failed attempts on {path}"
                        break
                    if self.cfg["seeks_help"] and not self.help_tried:
                        help_el = next((e for e in obs["elements"] if "help" in (e["text"] or "").lower() and e["tag"] == "a"), None)
                        if help_el:
                            self.help_tried = True
                            self.last_page_url = self.base_url + path
                            self.pending_thought.append(f"I'm stuck, so I click '{name_of(help_el)}'.")
                            self._record(obs, "click", f"Clicked '{name_of(help_el)}'", highlight=help_el["idx"])
                            self.history.append(f"clicked {name_of(help_el)}")
                            self._loc(help_el["idx"]).click(timeout=5000)
                            self.last = {"kind": "click", "path": path, "name": name_of(help_el), "help": True}
                            continue
                # patience for long flows
                screens = len([p for p in dict.fromkeys(self.pages) if not p.startswith("/help")])
                if screens > self.cfg["max_pages"]:
                    self._issue("too_many_steps", f"journey:{self.j['id']}", str(screens), blocking=True,
                                detail=" > ".join(dict.fromkeys(self.pages)), say=self.voice("too_many", n=screens))
                    self._record(obs, "end", "Gave up")
                    outcome, reason = "abandoned", f"Too many screens ({screens})"
                    break
                # decide
                plan = self.plan_rules(obs, path)
                if plan is None:
                    self._record(obs, "end", "No way forward", thought="I can't see anything that moves me forward. I give up.")
                    outcome, reason = "abandoned", f"No way forward on {path}"
                    break
                entering = len(self.pages) == 1
                desc = self._describe_plan(plan)
                for o in plan["ops"]:
                    if o.get("key"):
                        self.used_keys[path].add(o["key"])
                pre, self.pending_thought = self.pending_thought, []
                if plan["kind"] == "click":
                    ok = self._click_step(plan, obs, path, desc, entering, pre)
                else:
                    ok = self.act(plan, obs, path)
                    self._record(obs, "fill", desc, thought=plan.get("thought") or self._rule_thought(plan, entering), ops=plan["ops"], pre=pre)
                self.history.append(desc)
                if not ok:
                    outcome, reason = "blocked", f"Blocked by '{plan['ops'][0]['field']}' on {path}"
                    break
                if plan["kind"] == "click":
                    self.last = {"kind": "click", "path": path, "name": plan["ops"][0]["field"]}
                    self.last_page_url = obs["url"]
                else:
                    self.last = {"kind": "fill", "path": path}
            else:
                obs = self._observe()
                self._record(obs, "end", "Step limit reached", thought="I've been at this too long. I give up.")
        except Exception as e:
            self.log(f"session error {self.p['id']}/{self.j['id']}: {e}")
            outcome, reason = "error", str(e)[:200]
        finally:
            ctx.close()
        return {"outcome": outcome, "reason": reason, "steps": self.steps, "issues": self.issues,
                "pages": self.pages, "seconds": round(self.t), "axe": self.axe_raw}

    def _click_step(self, plan, obs, path, desc, entering, pre):
        """Run the pre-click checks, take the highlighted screenshot, then click."""
        op = plan["ops"][0]
        el = next(e for e in obs["elements"] if e["idx"] == op["idx"])
        thought = plan.get("thought") or self._rule_thought(plan, entering)
        # act() raises issues and clicks; capture the screenshot first with the same issues attached
        shot = self._shot(op["idx"])
        ok = self.act(plan, obs, path)
        say = " ".join(pre + [thought] + self.pending_thought).strip()
        self.steps.append({
            "n": len(self.steps) + 1, "path": path, "url": obs["url"], "title": obs["title"], "shot": shot,
            "kind": "click", "action": desc, "thought": say,
            "issues": [{"rule": i["rule"], "el": i["el"]} for i in self.step_issues], "t": round(self.t), "ops": plan["ops"],
            "target": {"x": el["x"], "y": el["y"], "w": el["w"], "h": el["h"]},
        })
        for rec in self.step_issues:
            rec["step"] = len(self.steps)
        self.pending_thought, self.step_issues = [], []
        self._emit()
        return ok

    def _emit(self):
        if self.on_step and self.steps:
            try:
                self.on_step(self.p, self.j, self.steps[-1])
            except Exception:
                pass

    @staticmethod
    def _fmt(sec):
        sec = int(sec)
        return f"{sec // 60} min {sec % 60} s" if sec >= 60 else f"{sec} s"
