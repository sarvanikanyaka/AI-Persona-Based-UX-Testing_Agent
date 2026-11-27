"""Code fixes for findings, and the Fix Simulator.

For every finding we write the code change a developer would make. Fixes that
live in the front end (labels, contrast, keyboard access, target size, text
size, alt text, wording) can also be applied live in the browser, so the
personas can be re-run against the fixed page to prove the fix works before
anyone ships it. Fixes that need server changes are shown as code only.
"""
import html
import json
import re

from .rules import JARGON

BROWSER_RULES = {"keyboard_blocked", "label", "missing_label", "color-contrast", "target-size", "small_target",
                 "small_text", "image-alt", "vague_cta", "jargon"}

# Plain replacements used when the simulator rewrites copy
PLAIN = {
    "authenticate your credentials to provision an account": "Create your account",
    "hit us up": "Contact us",
    "fire away": "Send message",
    "drop us a line": "send us a message",
    "our cx team will circle back asap": "we will reply within one business day",
    "circle back asap": "reply within one business day",
    "cx team": "support team",
    "circle back": "reply",
    "asap": "soon",
    "an rma": "a return",
    "rma": "return",
    "provision": "create",
    "credentials": "email and password",
    "authenticate": "confirm",
}


def cta_name(path, old):
    p = path.lower()
    if any(k in p for k in ("signup", "sign-up", "register", "join")):
        return "Create account"
    if any(k in p for k in ("contact", "support", "help")):
        return "Send message"
    if any(k in p for k in ("confirm", "review", "checkout", "payment", "pay")):
        return "Place order"
    return "Continue"


def build_patch(f):
    """Return {kind, lang, code, note} for one finding."""
    rule, el, page = f["rule"], f.get("element") or "", f.get("page") or ""
    nodes = f.get("nodes") or []
    sel = nodes[0]["target"] if nodes else ""
    e = html.escape
    if rule == "keyboard_blocked":
        return {"kind": "browser", "lang": "html", "note": "Replace the clickable div with a real button.",
                "code": f"<!-- before -->\n<div class=\"btn\" onclick=\"form.submit()\">{e(el)}</div>\n\n<!-- after -->\n<button type=\"submit\" class=\"btn\">{e(el)}</button>"}
    if rule in ("label", "missing_label"):
        return {"kind": "browser", "lang": "html", "note": "Give every field a visible label tied to it with for/id.",
                "code": "<!-- before -->\n<input type=\"email\" name=\"email\" placeholder=\"Email\">\n\n<!-- after -->\n<label for=\"email\">Email</label>\n<input type=\"email\" id=\"email\" name=\"email\" autocomplete=\"email\">"}
    if rule == "color-contrast":
        target = sel or ".btn.light"
        return {"kind": "browser", "lang": "css", "note": "Darken the text so contrast is at least 4.5:1.",
                "code": f"{target} {{\n  color: #1f1f1f;        /* was too light; now passes 4.5:1 */\n}}"}
    if rule in ("target-size", "small_target"):
        return {"kind": "browser", "lang": "html", "note": "Make the control 24px or larger and make its text clickable.",
                "code": "<!-- before -->\n<input type=\"checkbox\" name=\"terms\"> <span>I agree</span>\n\n<!-- after -->\n<input type=\"checkbox\" id=\"terms\" name=\"terms\" style=\"width:24px;height:24px\">\n<label for=\"terms\">I agree to the terms of use</label>"}
    if rule == "small_text":
        return {"kind": "browser", "lang": "css", "note": "Raise body text to at least 16px.",
                "code": f".tiny, main p {{\n  font-size: 16px;       /* was {e(el)}px */\n  line-height: 1.5;\n}}"}
    if rule == "image-alt":
        return {"kind": "browser", "lang": "html", "note": "Describe what each product image shows.",
                "code": "<!-- before -->\n<img src=\"/img/p1.svg\">\n\n<!-- after -->\n<img src=\"/img/p1.svg\" alt=\"Strider white low-top sneakers\">"}
    if rule == "vague_cta":
        new = cta_name(page, el)
        return {"kind": "browser", "lang": "html", "note": "Name the button after what it does.",
                "code": f"<!-- before -->\n<button type=\"submit\">{e(el)}</button>\n\n<!-- after -->\n<button type=\"submit\">{e(new)}</button>"}
    if rule == "jargon":
        terms = [t.strip() for t in re.split(r",| and \d+ more", el) if t.strip()]
        lines = []
        for t in terms[:6]:
            plain = PLAIN.get(t.lower())
            if plain:
                lines.append(f"- {t}\n+ {plain}")
            elif re.fullmatch(r"[A-Z]{2,4}-\d{2,3}", t):
                lines.append(f"- <option>{t}</option>\n+ <option>Describe the topic in words</option>")
        return {"kind": "browser", "lang": "diff", "note": "Rewrite in plain words. Internal codes need real names from the product team.",
                "code": "\n".join(lines) or "- " + el}
    if rule == "unclear_error":
        return {"kind": "server", "lang": "html", "note": "Needs a server change: say which field is wrong and what's expected, before people fail.",
                "code": "<label for=\"expiry\">Expiry date (MM/YY)</label>\n<input id=\"expiry\" name=\"expiry\" placeholder=\"MM/YY\"\n       aria-describedby=\"expiry-error\" aria-invalid=\"true\">\n<p id=\"expiry-error\" class=\"field-error\">\n  Enter the expiry date as MM/YY, for example 08/27.\n</p>"}
    if rule == "dead_end":
        return {"kind": "server", "lang": "html", "note": "Needs a working help page.",
                "code": f"<a href=\"/help/payment\">{e(el)}</a>\n<!-- and create /help/payment with an answer and a link back to the step -->"}
    if rule == "hidden_fee":
        return {"kind": "server", "lang": "html", "note": "Show every fee in the cart, or remove it.",
                "code": f"<div class=\"row\"><span>{e(el)}</span><span>₹149</span></div>  <!-- add to the cart summary -->\n<div class=\"row total\"><span>Total</span><span>₹2,048</span></div>"}
    if rule == "too_many_steps":
        return {"kind": "server", "lang": "text", "note": "Needs a flow change.",
                "code": "cart → address → shipping → payment → review → 'Are you sure?' → done\n\nbecomes\n\ncart → checkout (address + delivery + payment on one page) → done"}
    if rule == "heading-order":
        return {"kind": "server", "lang": "html", "note": "Use h2 for product names under the page h1.",
                "code": "<!-- before -->\n<h3>Strider white sneakers</h3>\n\n<!-- after -->\n<h2 class=\"card-title\">Strider white sneakers</h2>"}
    if rule == "llm_confusion":
        return {"kind": "browser", "lang": "text", "note": "Rewrite the confusing text.", "code": f.get("fix", "")}
    return {"kind": "server", "lang": "text", "note": "See the suggested fix.", "code": f.get("fix", "")}


def simulation_spec(findings):
    """Which browser fixes to apply, built from the accepted (or not rejected) findings."""
    rules, ctas, applied = set(), [], []
    for f in findings:
        if f["status"] == "rejected" or f["rule"] not in BROWSER_RULES:
            continue
        rules.add(f["rule"])
        applied.append(f["id"])
        if f["rule"] == "vague_cta" and f.get("element"):
            ctas.append({"from": f["element"], "to": cta_name(f["page"], f["element"])})
    return {"rules": sorted(rules), "ctas": ctas, "plain": PLAIN, "applied": applied}


PATCH_JS = r"""
(spec) => {
  const on = r => spec.rules.includes(r);
  const rgba = c => { const m = (c || '').match(/rgba?\(([^)]+)\)/); if (!m) return [0,0,0,0]; const p = m[1].split(',').map(parseFloat); return [p[0],p[1],p[2],p.length>3?p[3]:1]; };
  const bgOf = el => { let e = el; while (e) { const c = rgba(getComputedStyle(e).backgroundColor); if (c[3] > .5) return c; e = e.parentElement; } return [255,255,255,1]; };
  const lum = ([r,g,b]) => { const f = v => { v/=255; return v<=.03928 ? v/12.92 : Math.pow((v+.055)/1.055, 2.4); }; return .2126*f(r)+.7152*f(g)+.0722*f(b); };
  const ratio = (a,b) => { const x = lum(a), y = lum(b); return (Math.max(x,y)+.05)/(Math.min(x,y)+.05); };
  const hasLabel = el => el.getAttribute('aria-label') || (el.id && document.querySelector('label[for="' + CSS.escape(el.id) + '"]')) || el.closest('label');
  const fix = () => {
    if (on('keyboard_blocked')) document.querySelectorAll('[onclick]').forEach(el => {
      if (['A','BUTTON','INPUT','SELECT','TEXTAREA'].includes(el.tagName) || el.tabIndex >= 0) return;
      el.setAttribute('role', 'button'); el.tabIndex = 0;
      el.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); el.click(); } });
    });
    if (on('label') || on('missing_label')) document.querySelectorAll('input:not([type=hidden]):not([type=checkbox]):not([type=radio]):not([type=submit]):not([type=button]), select, textarea').forEach((el, i) => {
      if (hasLabel(el)) return;
      const text = el.getAttribute('placeholder') || el.getAttribute('name'); if (!text) return;
      if (!el.id) el.id = '__ft_field_' + i;
      const l = document.createElement('label'); l.htmlFor = el.id; l.textContent = text;
      l.style.cssText = 'display:block;font:600 14px Arial,sans-serif;margin:14px 0 4px;color:#2b2622';
      el.parentNode.insertBefore(l, el); el.style.marginTop = '0';
    });
    if (on('target-size') || on('small_target') || on('label')) document.querySelectorAll('input[type=checkbox], input[type=radio]').forEach((el, i) => {
      const r = el.getBoundingClientRect();
      if (r.width < 24) { el.style.width = '22px'; el.style.height = '22px'; el.style.verticalAlign = 'middle'; }
      if (!hasLabel(el)) {
        const sib = el.nextElementSibling;
        if (!el.id) el.id = '__ft_check_' + i;
        if (sib && sib.tagName !== 'LABEL' && sib.textContent.trim()) {
          const l = document.createElement('label'); l.htmlFor = el.id; l.textContent = sib.textContent.trim(); l.style.fontSize = '15px'; l.style.marginLeft = '8px';
          sib.replaceWith(l);
        }
      }
    });
    if (on('small_text')) document.querySelectorAll('main *').forEach(el => {
      if (el.children.length > 3) return;
      if (parseFloat(getComputedStyle(el).fontSize) < 14) el.style.fontSize = '16px';
    });
    if (on('color-contrast')) document.querySelectorAll('main *, header *').forEach(el => {
      if (!el.textContent.trim() || el.children.length > 3) return;
      const s = getComputedStyle(el); const bg = bgOf(el);
      if (ratio(rgba(s.color), bg) < 4.5) el.style.color = lum(bg) > .4 ? '#1f1f1f' : '#ffffff';
    });
    if (on('image-alt')) document.querySelectorAll('img:not([alt])').forEach(img => {
      const card = img.closest('div, figure, article, li');
      const h = card && card.querySelector('h1, h2, h3, h4');
      img.alt = h ? h.textContent.trim() : '';
    });
    if (on('vague_cta')) document.querySelectorAll('button, a, input[type=submit], [role=button], [onclick]').forEach(el => {
      const t = (el.innerText || el.value || '').trim();
      const hit = spec.ctas.find(c => c.from.toLowerCase() === t.toLowerCase());
      if (!hit) return;
      if (el.tagName === 'INPUT') el.value = hit.to; else el.textContent = hit.to;
    });
    if (on('jargon') || on('vague_cta')) {
      const keys = Object.keys(spec.plain).sort((a, b) => b.length - a.length);
      const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
      const nodes = []; while (walker.nextNode()) nodes.push(walker.currentNode);
      nodes.forEach(n => {
        let v = n.nodeValue, changed = false;
        keys.forEach(k => {
          const re = new RegExp('(^|[^a-z])(' + k.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + ')(?=[^a-z]|$)', 'gi');
          v = v.replace(re, (m, pre, word) => { changed = true; const r = spec.plain[k]; return pre + (word[0] === word[0].toUpperCase() ? r[0].toUpperCase() + r.slice(1) : r); });
        });
        if (changed) n.nodeValue = v;
      });
    }
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', fix); else fix();
}
"""


def init_script(spec):
    return f"({PATCH_JS})({json.dumps(spec)});"
