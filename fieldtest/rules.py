"""Finding catalog: how each kind of issue is titled, explained, fixed and ranked."""
import re

SEV_WEIGHT = {"critical": 100, "high": 70, "medium": 40, "low": 15}
SEV_ORDER = ["critical", "high", "medium", "low"]

# Persona-observed issues that map onto an axe rule, so both merge into one finding
PERSONA_TO_AXE = {"low_contrast": "color-contrast", "missing_label": "label", "small_target": "target-size"}

CATALOG = {
    "keyboard_blocked": {
        "category": "Accessibility", "severity": "critical", "wcag": "2.1.1 Keyboard",
        "title": "'{el}' can't be reached with the keyboard",
        "why": "The control is built as a clickable <div> with no tabindex or key handler. Keyboard and screen-reader users tab straight past it, so there is no way to move forward and the journey stops here.",
        "fix": "Use a real <button type=\"submit\"> for '{el}'. If a custom element is unavoidable, add role=\"button\", tabindex=\"0\" and handle Enter and Space.",
    },
    "dead_end": {
        "category": "Friction", "severity": "high", "wcag": "",
        "title": "'{el}' leads to a dead end",
        "why": "A persona who got stuck followed '{el}' and landed on a page with an error and no way back to the task. People who look for help are the ones most likely to drop off when help is broken.",
        "fix": "Point '{el}' at a working help page that answers the question on this step, and add a link back to the step the person came from.",
    },
    "unclear_error": {
        "category": "Friction", "severity": "high", "wcag": "3.3.1 Error Identification, 3.3.3 Error Suggestion",
        "title": "Error message doesn't say what to fix",
        "why": "The page showed \"{el}\". It doesn't say which field is wrong or what the right format is, so personas had to guess and retry.",
        "fix": "Show the error next to the field it belongs to and say exactly what's expected, for example \"Enter the expiry date as MM/YY, like 08/27\". State format rules before people type, not after they fail.",
    },
    "too_many_steps": {
        "category": "Friction", "severity": "medium", "wcag": "",
        "title": "Journey takes {el} screens",
        "why": "Completing this journey took {el} screens. Every extra screen is another chance to drop off, and confirmation pages like 'Are you sure?' add a click without adding information.",
        "fix": "Combine related steps into one page (address, delivery speed and payment can share a page), show progress, and remove the extra confirmation screen. Let people review and pay in one place.",
    },
    "hidden_fee": {
        "category": "Trust", "severity": "high", "wcag": "",
        "title": "'{el}' appears only at the last step",
        "why": "This charge was not shown in the cart or earlier steps and first appears just before paying. Surprise costs are one of the most common reasons people abandon a checkout, and they hurt trust.",
        "fix": "Show every fee in the cart and on the product page, or remove the fee. The total people see first should be the total they pay.",
    },
    "vague_cta": {
        "category": "Content", "severity": "medium", "wcag": "2.4.6 Headings and Labels",
        "title": "Button label '{el}' doesn't say what happens next",
        "why": "'{el}' doesn't describe the action. Personas hesitated before pressing it because they couldn't tell whether it would submit, pay or move to another page.",
        "fix": "Name the button after the outcome, for example 'Create account' or 'Send message'.",
    },
    "jargon": {
        "category": "Content", "severity": "medium", "wcag": "3.1.3 Unusual Words",
        "title": "Unclear wording: {el}",
        "why": "Personas reading in a second language, or new to online shopping, stopped at \"{el}\". Internal codes, idioms and technical words force people to guess.",
        "fix": "Replace it with plain words: {plain}.",
    },
    "small_text": {
        "category": "Accessibility", "severity": "medium", "wcag": "1.4.4 Resize Text",
        "title": "Body text is only {el}px",
        "why": "Text at {el}px is hard to read for older users and people with low vision, who had to zoom in or lean closer to read it.",
        "fix": "Use at least 16px for body copy and 14px for secondary text.",
    },
    "small_target": {
        "category": "Accessibility", "severity": "medium", "wcag": "2.5.8 Target Size (Minimum)",
        "title": "'{el}' is too small to click reliably",
        "why": "The target is about {detail}. Personas with reduced motor precision missed it on the first try.",
        "fix": "Make the control at least 24 x 24px (44 x 44px is better) and make its text label clickable too by wrapping it in a <label>.",
    },
    "low_contrast": {
        "category": "Accessibility", "severity": "high", "wcag": "1.4.3 Contrast (Minimum)",
        "title": "Text on '{el}' has low contrast",
        "why": "Contrast is {detail}, below the 4.5:1 minimum. Personas with low vision couldn't read it without zooming further.",
        "fix": "Darken the text or the background until contrast is at least 4.5:1.",
    },
    "missing_label": {
        "category": "Accessibility", "severity": "high", "wcag": "1.3.1 Info and Relationships, 3.3.2 Labels or Instructions",
        "title": "Form fields rely on placeholder text instead of labels",
        "why": "The placeholder disappears once you start typing, and screen readers don't treat it as a label. Personas who zoom in or come back to a field lose track of what it was for.",
        "fix": "Add a visible <label for=...> above every field and keep placeholders only for examples.",
    },
    "llm_confusion": {
        "category": "Content", "severity": "medium", "wcag": "",
        "title": "{el}",
        "why": "{detail}",
        "fix": "{plain}",
    },
}

# Curated fixes for the axe rules we see most often
AXE_FIX = {
    "color-contrast": "Darken the text or the background until contrast is at least 4.5:1 for normal text and 3:1 for large text.",
    "label": "Add a visible <label for=...> for every form field. Placeholders aren't labels.",
    "image-alt": "Add alt text that names what the image shows, for example alt=\"Strider white low-top sneakers\". Use alt=\"\" only for decorative images.",
    "button-name": "Give the button visible text or an aria-label that describes the action.",
    "link-name": "Give the link text that says where it goes.",
    "select-name": "Add a <label> for the dropdown.",
    "target-size": "Make interactive targets at least 24 x 24px, or add enough spacing around them.",
    "html-has-lang": "Add lang=\"en\" to the <html> element.",
    "region": "Put page content inside landmarks such as <main> and <nav>.",
    "landmark-one-main": "Wrap the main content in a single <main> element.",
    "page-has-heading-one": "Add one <h1> that names the page.",
    "heading-order": "Don't skip heading levels; go from h1 to h2 to h3.",
    "autocomplete-valid": "Use valid autocomplete values such as name, email and cc-number.",
    "label-title-only": "Use a visible <label> rather than only a title attribute.",
}
AXE_SEV = {"critical": "critical", "serious": "high", "moderate": "medium", "minor": "low"}

# Jargon lexicon: term -> plainer alternative
JARGON = {
    "provision": "\"create\"",
    "authenticate": "\"sign in\" or \"check your details\"",
    "credentials": "\"email and password\"",
    "validation failed": "a sentence that says what to change",
    "pwd_policy": "the actual password rule, in words",
    "rma": "\"return\"",
    "cx team": "\"support team\"",
    "circle back": "\"reply\"",
    "asap": "a real time, such as \"within one business day\"",
    "hit us up": "\"Contact us\"",
    "drop us a line": "\"send us a message\"",
    "fire away": "\"Send message\"",
    "error 422": "a sentence that says what to change",
}
CODE_RE = re.compile(r"\b[A-Z]{2,4}-\d{2,3}\b")
VAGUE_CTA = {"proceed", "fire away", "go", "ok", "click here", "do it", "yes, proceed", "submit"}
GUIDANCE_WORDS = re.compile(r"\b(must|should|enter|use|at least|include|includ|try|like|for example|e\.g\.|choose|select|digits|characters)\b", re.I)
ERROR_CODE_RE = re.compile(r"(\b\d{3}\b|_|\(|\bERR\b|\berror:)", re.I)


def find_jargon(text):
    hits = []
    for term, plain in JARGON.items():
        m = re.search(r"(?<![a-z])" + re.escape(term) + r"(?![a-z])", text, re.I)
        if m:
            hits.append((m.group(0), plain))
    for code in CODE_RE.findall(text):
        hits.append((code, "a descriptive option name, such as \"Billing or payment\""))
    return hits


def is_unclear_error(msg):
    m = msg.strip()
    if not m:
        return False
    if ERROR_CODE_RE.search(m):
        return True
    return len(m) < 40 and not GUIDANCE_WORDS.search(m)
