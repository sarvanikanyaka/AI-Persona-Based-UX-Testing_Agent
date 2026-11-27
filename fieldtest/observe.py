"""What the persona can see on the page: interactive elements with their
accessible names, sizes, contrast and keyboard reachability, plus errors,
headings and any fee lines."""

OBSERVE_JS = r"""
() => {
  const vis = el => {
    const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && parseFloat(s.opacity) > 0.05;
  };
  const rgba = c => { const m = (c || '').match(/rgba?\(([^)]+)\)/); if (!m) return [0,0,0,0];
    const p = m[1].split(',').map(x => parseFloat(x)); return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1]; };
  const bgOf = el => { let e = el; while (e) { const c = rgba(getComputedStyle(e).backgroundColor); if (c[3] > 0.5) return c; e = e.parentElement; } return [255,255,255,1]; };
  const lum = ([r,g,b]) => { const f = v => { v /= 255; return v <= 0.03928 ? v/12.92 : Math.pow((v+0.055)/1.055, 2.4); }; return 0.2126*f(r) + 0.7152*f(g) + 0.0722*f(b); };
  const contrast = (a, b) => { const L1 = lum(a), L2 = lum(b); return (Math.max(L1,L2)+0.05)/(Math.min(L1,L2)+0.05); };
  const clean = s => (s || '').replace(/\s+/g, ' ').trim();
  const labelOf = el => {
    if (el.getAttribute('aria-label')) return clean(el.getAttribute('aria-label'));
    const lb = el.getAttribute('aria-labelledby');
    if (lb) { const t = lb.split(' ').map(id => document.getElementById(id)).filter(Boolean).map(n => n.innerText).join(' '); if (clean(t)) return clean(t); }
    if (el.id) { const l = document.querySelector('label[for="' + CSS.escape(el.id) + '"]'); if (l) return clean(l.innerText); }
    const pl = el.closest('label'); if (pl) return clean(pl.innerText);
    return '';
  };
  document.querySelectorAll('[data-ft-idx]').forEach(e => e.removeAttribute('data-ft-idx'));
  const sel = 'a[href],button,input,select,textarea,[role=button],[onclick],[tabindex]';
  const els = [...document.querySelectorAll(sel)].filter(e => e.type !== 'hidden' && vis(e) && !e.closest('#__ft_overlay'));
  const out = [];
  els.forEach((el, i) => {
    el.setAttribute('data-ft-idx', String(i));
    const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    const tag = el.tagName.toLowerCase();
    const native = ['a','button','input','select','textarea'].includes(tag);
    const text = clean(el.innerText || ((tag === 'input' && ['submit','button','reset'].includes(el.type)) ? el.value : '') || '').slice(0, 80);
    const label = labelOf(el);
    let role = tag;
    if (tag === 'input') role = (el.type || 'text').toLowerCase();
    if (!native) role = 'clickable';
    const textColor = rgba(s.color);
    const item = {
      idx: i, tag, role, text, label,
      name: el.getAttribute('name') || '', id: el.id || '',
      placeholder: el.getAttribute('placeholder') || '',
      value: (tag === 'select') ? (el.value || '') : (['checkbox','radio'].includes(el.type) ? '' : (el.value || '')),
      checked: !!el.checked, required: !!el.required,
      href: tag === 'a' ? el.getAttribute('href') : '',
      inForm: !!el.closest('form'),
      formId: el.form ? [...document.forms].indexOf(el.form) : (el.closest('form') ? [...document.forms].indexOf(el.closest('form')) : -1),
      submit: (tag === 'button' && (el.type || 'submit') === 'submit') || (tag === 'input' && el.type === 'submit'),
      x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height),
      fontSize: parseFloat(s.fontSize),
      contrast: Math.round(contrast(textColor, bgOf(el)) * 100) / 100,
      focusable: el.tabIndex >= 0 && !el.disabled,
      inNav: !!el.closest('nav, header'),
      options: tag === 'select' ? [...el.options].map(o => ({value: o.value, text: clean(o.text)})) : [],
      group: el.name && el.type === 'radio' ? el.name : ''
    };
    out.push(item);
  });
  // faint or tiny visible text (not only interactive)
  const textNodes = [...document.querySelectorAll('main p, main span, main div, main li, main label, main h1, main td, p, label, span')]
    .filter(e => vis(e) && clean(e.innerText).length > 2 && [...e.childNodes].some(n => n.nodeType === 3 && clean(n.textContent).length > 2));
  const faint = []; const tiny = [];
  const seen = new Set();
  textNodes.forEach(e => {
    if (seen.has(e)) return; seen.add(e);
    const s = getComputedStyle(e); const c = contrast(rgba(s.color), bgOf(e)); const fs = parseFloat(s.fontSize);
    const t = clean(e.innerText).slice(0, 60);
    if (c < 4.5) faint.push({text: t, contrast: Math.round(c*100)/100});
    if (fs < 14) tiny.push({text: t, px: fs});
  });
  const errs = [...document.querySelectorAll('[role=alert], .error, .ferr, [aria-live]')].filter(vis).map(e => clean(e.innerText)).filter(Boolean);
  const heads = [...document.querySelectorAll('h1, h2')].filter(vis).map(e => clean(e.innerText)).slice(0, 6);
  const body = clean(document.body ? document.body.innerText : '');
  const fees = [];
  document.querySelectorAll('.row, tr, li, p, div').forEach(e => {
    const t = clean(e.innerText);
    if (t.length < 60 && /(fee|surcharge|charge)/i.test(t) && /(₹|\$|rs\.?|inr)\s?\d/i.test(t) && e.children.length <= 3) fees.push(t);
  });
  return { url: location.href, path: location.pathname, title: document.title, headings: heads, errors: errs,
           elements: out, faint: faint.slice(0, 12), tiny: tiny.slice(0, 12), body: body.slice(0, 2500),
           fees: [...new Set(fees)], elementCount: out.filter(e => !e.inNav).length };
}
"""

HIGHLIGHT_JS = r"""
(idx) => {
  const old = document.getElementById('__ft_overlay'); if (old) old.remove();
  if (idx === null || idx === undefined) return;
  const el = document.querySelector('[data-ft-idx="' + idx + '"]'); if (!el) return;
  el.scrollIntoView({block: 'center', inline: 'nearest'});
  const r = el.getBoundingClientRect();
  const o = document.createElement('div'); o.id = '__ft_overlay';
  o.style.cssText = 'position:fixed;z-index:2147483647;pointer-events:none;border:3px solid #ff4f1f;box-shadow:0 0 0 4px rgba(255,79,31,.25);' +
    'left:' + (r.x - 5) + 'px;top:' + (r.y - 5) + 'px;width:' + (r.width + 10) + 'px;height:' + (r.height + 10) + 'px;';
  document.body.appendChild(o);
}
"""

CLEAR_JS = "() => { const o = document.getElementById('__ft_overlay'); if (o) o.remove(); }"


def name_of(el):
    """The text a person would use to describe this element."""
    return el.get("label") or el.get("text") or el.get("placeholder") or el.get("name") or el.get("role")


def describe(el):
    return f"{el['idx']}: {el['role']} \"{name_of(el)}\"" + (f" placeholder=\"{el['placeholder']}\"" if el.get("placeholder") else "") \
        + (f" value=\"{el['value']}\"" if el.get("value") else "") + (" [checked]" if el.get("checked") else "")
