"""Persona library: who the agent pretends to be, and how that changes behaviour.

Every number here is used by the agent:
  min_contrast  text below this contrast ratio is hard for the persona to read
  min_font      body text smaller than this (px) is a struggle
  min_target    click targets smaller than this (px) get missed on the first try
  patience      how many failed attempts on one page before giving up
  max_pages     how many screens the persona tolerates in one journey
  seconds       rough seconds per action, used for the time-on-task estimate
"""

PERSONAS = [
    {
        "id": "first_time",
        "color": "#7A5AF8",
        "name": "Meera",
        "age": 29,
        "title": "First-time online shopper",
        "summary": "Rarely shops online. Reads every word, is unsure about jargon and looks for help as soon as something goes wrong.",
        "goals": ["Finish the task without making a mistake", "Understand what each button will do before pressing it"],
        "abilities": {"Vision": "Typical", "Motor": "Typical", "Language": "Fluent English", "Input": "Mouse"},
        "behaviors": ["Reads all copy", "Clicks help links when stuck", "Worried by surprise costs"],
        "cfg": {"min_contrast": 3.0, "min_font": 12, "min_target": 20, "patience": 3, "max_pages": 10,
                "seconds": 8, "seeks_help": True, "jargon_sensitive": True, "keyboard_only": False,
                "label_dependent": False, "cost_sensitive": True},
        "viewport": [1280, 800], "scale": 1,
    },
    {
        "id": "elderly",
        "color": "#0E9384",
        "name": "Raghavan",
        "age": 68,
        "title": "Older adult",
        "summary": "Retired teacher using a laptop trackpad. Small text and small targets slow him down, and error codes make him anxious.",
        "goals": ["Complete the task at his own pace", "Avoid anything that looks risky"],
        "abilities": {"Vision": "Needs larger text", "Motor": "Reduced precision", "Language": "Fluent English", "Input": "Trackpad"},
        "behaviors": ["Moves slowly and carefully", "Misses small click targets", "Re-reads error messages"],
        "cfg": {"min_contrast": 4.5, "min_font": 14, "min_target": 32, "patience": 3, "max_pages": 10,
                "seconds": 12, "seeks_help": False, "jargon_sensitive": True, "keyboard_only": False,
                "label_dependent": False, "cost_sensitive": True},
        "viewport": [1280, 800], "scale": 1,
    },
    {
        "id": "low_vision",
        "color": "#DD2590",
        "name": "Anita",
        "age": 41,
        "title": "Low-vision user",
        "summary": "Has low vision and browses at 200% zoom. Depends on visible labels and strong contrast to know what each field is.",
        "goals": ["Read every label and button", "Know which field she is in"],
        "abilities": {"Vision": "Low vision, 200% zoom", "Motor": "Typical", "Language": "Fluent English", "Input": "Mouse and zoom"},
        "behaviors": ["Zooms in on faint text", "Loses placeholder hints once she types", "Needs labels, not placeholders"],
        "cfg": {"min_contrast": 4.5, "min_font": 14, "min_target": 24, "patience": 3, "max_pages": 10,
                "seconds": 14, "seeks_help": False, "jargon_sensitive": False, "keyboard_only": False,
                "label_dependent": True, "cost_sensitive": False},
        "viewport": [640, 400], "scale": 2,
    },
    {
        "id": "non_native",
        "color": "#2E90FA",
        "name": "Kenji",
        "age": 34,
        "title": "Non-native English speaker",
        "summary": "Comfortable online, but English is his second language. Idioms, abbreviations and internal codes slow him down.",
        "goals": ["Understand each step without a translator", "Pick the right option the first time"],
        "abilities": {"Vision": "Typical", "Motor": "Typical", "Language": "English as a second language", "Input": "Mouse"},
        "behaviors": ["Stops at idioms and abbreviations", "Guesses when options are codes", "Reads error messages literally"],
        "cfg": {"min_contrast": 3.0, "min_font": 12, "min_target": 20, "patience": 3, "max_pages": 10,
                "seconds": 10, "seeks_help": False, "jargon_sensitive": True, "keyboard_only": False,
                "label_dependent": False, "cost_sensitive": False},
        "viewport": [1280, 800], "scale": 1,
    },
    {
        "id": "power_user",
        "color": "#E8890C",
        "name": "Dev",
        "age": 26,
        "title": "Impatient power user",
        "summary": "Keyboard-only and fast. Tabs through forms, never reaches for the mouse and leaves when a flow drags on.",
        "goals": ["Finish in as few steps as possible", "Never touch the mouse"],
        "abilities": {"Vision": "Typical", "Motor": "Typical", "Language": "Fluent English", "Input": "Keyboard only"},
        "behaviors": ["Uses Tab and Enter only", "Gives up after one failed attempt", "Abandons long flows"],
        "cfg": {"min_contrast": 3.0, "min_font": 11, "min_target": 0, "patience": 1, "max_pages": 6,
                "seconds": 3, "seeks_help": False, "jargon_sensitive": False, "keyboard_only": True,
                "label_dependent": False, "cost_sensitive": False},
        "viewport": [1440, 900], "scale": 1,
    },
]

BY_ID = {p["id"]: p for p in PERSONAS}


def initials(p):
    return p["name"][:2]


# ---------------------------------------------------------------- persona builder
import re as _re

_BASE = {"min_contrast": 3.0, "min_font": 12, "min_target": 20, "patience": 3, "max_pages": 10, "seconds": 8,
         "seeks_help": False, "jargon_sensitive": False, "keyboard_only": False, "label_dependent": False,
         "cost_sensitive": False}


def build_from_text(text, name=""):
    """Turn a plain-English description into a persona the agent can play.
    Every trait it detects is listed in 'detected' so the user can see why."""
    t = " " + text.lower() + " "
    cfg = dict(_BASE)
    abilities = {"Vision": "Typical", "Motor": "Typical", "Language": "Fluent English", "Input": "Mouse"}
    behaviors, detected = [], []
    voice = "first_time"
    viewport, scale = [1280, 800], 1
    m = _re.search(r"(\d{2})[\s-]*(?:year|yr|yo)", t) or _re.search(r"\baged? (\d{2})", t)
    age = int(m.group(1)) if m else None

    def has(*words):
        return any(_re.search(r"\b" + w, t) for w in words)

    if (age and age >= 62) or has("elderly", "older", "senior", "retired", "grand(mother|father|ma|pa)"):
        cfg.update(min_font=14, min_target=32, seconds=12, min_contrast=4.5, jargon_sensitive=True, cost_sensitive=True)
        abilities.update(Vision="Needs larger text", Motor="Reduced precision")
        behaviors += ["Moves slowly and carefully", "Misses small click targets"]
        detected.append("Older adult: needs larger text and bigger targets")
        voice = "elderly"
    if has("phone", "mobile", "smartphone", "android", "iphone"):
        viewport, scale = [390, 844], 2
        cfg["min_target"] = max(cfg["min_target"], 32)
        abilities["Input"] = "Touchscreen phone"
        behaviors.append("Taps with a finger on a small screen")
        detected.append("Uses a phone: 390px screen, touch-sized targets")
    if has("shak", "tremor", "parkinson", "arthritis", "motor", "unsteady"):
        cfg.update(min_target=44, seconds=max(cfg["seconds"], 12))
        abilities["Motor"] = "Tremor, imprecise pointing"
        behaviors.append("Misses anything smaller than a fingertip")
        detected.append("Motor difficulty: targets under 44px get missed")
        voice = "elderly"
    if has("low vision", "low-vision", "glaucoma", "cataract", "poor eyesight", "zoom", "partially sighted", "visually impaired"):
        cfg.update(min_contrast=4.5, min_font=14, label_dependent=True, seconds=14)
        abilities["Vision"] = "Low vision, zooms in"
        if viewport[0] > 700:
            viewport, scale = [640, 400], 2
        behaviors.append("Zooms in and relies on labels and contrast")
        detected.append("Low vision: 200% zoom, needs contrast and labels")
        voice = "low_vision"
    if has("blind", "screen reader", "keyboard", "no mouse", "can't use a mouse", "cannot use a mouse"):
        cfg.update(keyboard_only=True, label_dependent=True)
        abilities["Input"] = "Keyboard only"
        behaviors.append("Moves with Tab and Enter only")
        detected.append("Keyboard only: anything unreachable by Tab blocks them")
        if voice == "first_time":
            voice = "power_user"
    if has("non-native", "second language", "learning english", "basic english", "limited english", "reads? (hindi|tamil|telugu|kannada|marathi|bengali|spanish|arabic|chinese|japanese)",
           "(hindi|tamil|telugu|kannada|marathi|bengali|spanish|arabic|chinese|japanese)[- ]speak", "(hindi|tamil|telugu|kannada|marathi|bengali) first"):
        cfg["jargon_sensitive"] = True
        abilities["Language"] = "English as a second language"
        behaviors.append("Stops at idioms, abbreviations and codes")
        detected.append("Second-language English: flags jargon and idioms")
        if voice == "first_time":
            voice = "non_native"
    if has("dyslex", "adhd", "cognitive", "memory", "easily confused", "anxious"):
        cfg.update(jargon_sensitive=True, min_font=max(cfg["min_font"], 14), patience=2)
        behaviors.append("Needs plain words and short steps")
        detected.append("Cognitive load: plain language, fewer steps, less patience")
    if has("impatient", "busy", "hurry", "rush", "fast", "power user", "developer", "no time"):
        cfg.update(patience=1, max_pages=6, seconds=min(cfg["seconds"], 4))
        behaviors.append("Abandons long or broken flows")
        detected.append("Impatient: gives up after 1 failed attempt or 6 screens")
        if voice == "first_time":
            voice = "power_user"
    if has("first time", "first-time", "never (shopped|used|bought)", "new to", "not tech", "beginner", "rarely"):
        cfg.update(seeks_help=True, jargon_sensitive=True, cost_sensitive=True)
        behaviors.append("Looks for help when stuck")
        detected.append("New to this: looks for help, worried by surprises")
    if has("budget", "price", "cost", "money", "student"):
        cfg["cost_sensitive"] = True
        detected.append("Cost-conscious: notices surprise fees")
    if not detected:
        detected.append("No special traits found, so this persona uses typical settings")

    import hashlib, uuid
    pool = ["Priya", "Arjun", "Fatima", "Rohan", "Sara", "Vikram", "Nisha", "Joseph", "Lakshmi", "Imran"]
    pick = pool[int(hashlib.md5(text.encode()).hexdigest(), 16) % len(pool)]
    first = name.strip() or (_re.findall(r"\b(?:named|called)\s+([A-Z][a-z]+)", text) or [pick])[0]
    pid = "custom_" + _re.sub(r"[^a-z0-9]+", "_", first.lower()).strip("_") + "_" + uuid.uuid4().hex[:4]
    title = text.strip().rstrip(".")
    title = title[0].upper() + title[1:] if title else "Custom persona"
    return {
        "id": pid, "name": first, "age": age or "", "title": (title[:60] + "…") if len(title) > 60 else title,
        "summary": text.strip(), "goals": ["Finish the task without help"],
        "abilities": abilities, "behaviors": behaviors or ["Typical behaviour"], "detected": detected,
        "cfg": cfg, "viewport": viewport, "scale": scale, "voice": voice, "custom": True,
        "color": ["#C4320A", "#4E5BA6", "#099250", "#BA24D5", "#6172F3", "#B54708"][int(hashlib.md5(pid.encode()).hexdigest(), 16) % 6],
    }


def register(p):
    if p["id"] not in BY_ID:
        PERSONAS.append(p)
    BY_ID[p["id"]] = p
