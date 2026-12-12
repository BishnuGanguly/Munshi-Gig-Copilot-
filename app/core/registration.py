"""A new rider signs up by voice: name, city, the apps they work on, and whether to start with a sample book.

Four short questions, each answered by voice (or typed). Every answer is read by code, not a model: a city is
matched against the cities Munshi knows (app/core/places.py, with old and Hindi names), apps against the
platform spellings speech-to-text produces (app/text/normalize.py), and the last answer is a yes or a no. An
answer that cannot be read is asked again with a hint, never guessed.

The questions are asked in the rider's own way of speaking: Hindi in Devanagari, Hinglish, or English, judged
from their latest answer. The state of the sign-up travels with the page (a small JSON object), so a half-done
sign-up leaves nothing in the database; only the last step creates the rider.

With a sample book, the rider's last four weeks are filled from a profile made for THEIR city and apps
(demo_data.profile_for): a Rapido rider in Pune gets bike-taxi fares and petrol, a Uber driver in Chennai gets
cab fares, CNG and a car EMI.
"""
import difflib
import json
import re

from app.text import script
from app.text.normalize import PLATFORMS as PLATFORM_SPELLINGS
from app.text.normalize import canonical_platforms

from . import db, demo_data, places, validate

STEPS = ("name", "city", "platforms", "sample")
MAX_NAME = 30
MAX_TRIES = 3                  # the same question asked this many times, then the step is skipped or defaulted

# Names a rider says for a city that are not its name in places.CITIES.
CITY_ALIASES = {
    "bangalore": "Bengaluru", "bengaluru": "Bengaluru", "banglore": "Bengaluru", "bangaluru": "Bengaluru",
    "बेंगलुरु": "Bengaluru", "बैंगलोर": "Bengaluru", "बेंगलुरू": "Bengaluru", "बंगलौर": "Bengaluru",
    "new delhi": "Delhi", "dilli": "Delhi", "दिल्ली": "Delhi", "नई दिल्ली": "Delhi",
    "bombay": "Mumbai", "mumbai": "Mumbai", "मुंबई": "Mumbai", "बॉम्बे": "Mumbai",
    "gurgaon": "Gurugram", "गुड़गांव": "Gurugram", "गुरुग्राम": "Gurugram",
    "calcutta": "Kolkata", "कोलकाता": "Kolkata", "कलकत्ता": "Kolkata",
    "madras": "Chennai", "चेन्नई": "Chennai", "हैदराबाद": "Hyderabad", "पुणे": "Pune", "पूना": "Pune",
    "poona": "Pune", "mysore": "Mysuru", "mangalore": "Mangaluru", "hubli": "Hubballi", "vizag": "Visakhapatnam",
    "trivandrum": "Thiruvananthapuram", "cochin": "Kochi", "baroda": "Vadodara", "नोएडा": "Noida",
    "जयपुर": "Jaipur", "लखनऊ": "Lucknow", "अहमदाबाद": "Ahmedabad", "पटना": "Patna", "इंदौर": "Indore",
    "भोपाल": "Bhopal", "चंडीगढ़": "Chandigarh", "नागपुर": "Nagpur", "सूरत": "Surat", "कानपुर": "Kanpur",
}
CITY_NAMES = {c[0].lower(): c[0] for c in places.CITIES}
REGION_OF = {c[0]: c[1] for c in places.CITIES}

_NAME_FILLER = re.compile(
    r"(?i)\b(mera|meraa|mere|my|naam|nam|name|is|hai|he|h|main|mai|me|i|am|i'm|im|ji|hoon|hu|hun|bhai|"
    r"call|me|this|it's|its|sir|madam|aap|mujhe|bulao|bulaiye|kehte|kahte|log|hain)\b|मेरा|नाम|है|मैं|हूँ|हूं|जी")
_SKIP = re.compile(r"(?i)\b(skip|chhodo|chodo|baad mein|later|rehne do|nahi batana)\b|छोड़ो|बाद में")
_NONE_OF_THEM = re.compile(r"(?i)\b(koi nahi|none|kuch nahi|other|dusra|doosra|aur koi)\b|कोई नहीं")
_YES_WORDS = re.compile(r"(?i)\b(haan|han|ha|haa|yes|yeah|yep|ok|okay|theek|thik|sure|bilkul|zaroor|jaroor|"
                        r"bana|banao|bana do|chahiye|please|kar do|karo)\b|हाँ|हां|जी हाँ|ठीक|बनाओ|बना दो|चाहिए")
_NO_WORDS = re.compile(r"(?i)\b(nahi|nahin|nai|no|nope|mat|na|khali|empty|zaroorat nahi)\b|नहीं|मत|ना")


# ------------------------------------------------------------------ reading an answer
def read_name(text: str) -> str | None:
    """"Mera naam Ravi Kumar hai" -> "Ravi Kumar". Letters only, at most two words; None if nothing is left."""
    # [^\W\d_] with the Devanagari block: a name's vowel signs and virama are marks, not letters (लक्ष्मी)
    words = [w for w in re.findall(r"(?:[^\W\d_]|[\u0900-\u097F])+", _NAME_FILLER.sub(" ", text or ""))
             if len(w) > 1 or not w.isascii()]
    if not words:
        return None
    name = " ".join(w[:1].upper() + w[1:] if w.isascii() else w for w in words[:2])
    return name[:MAX_NAME]


def read_city(text: str) -> str | None:
    """A city Munshi knows, from what the rider said ("main Bangalore mein kaam karta hoon" -> "Bengaluru")."""
    low = (text or "").lower()
    for alias in sorted({**CITY_ALIASES, **CITY_NAMES}, key=len, reverse=True):
        if re.search(rf"(?<![\w]){re.escape(alias)}(?![\w])", low) if alias.isascii() else alias in low:
            return CITY_ALIASES.get(alias) or CITY_NAMES[alias]
    candidates = list(CITY_NAMES) + [a for a in CITY_ALIASES if a.isascii()]
    for word in re.findall(r"[a-z]{4,}", low):                     # a spelling speech-to-text got slightly wrong
        close = difflib.get_close_matches(word, candidates, n=1, cutoff=0.8)
        if close:
            return CITY_ALIASES.get(close[0]) or CITY_NAMES[close[0]]
    return None


def read_platforms(text: str) -> list[str]:
    """The apps named, in the order said: "Swiggy aur Zomato dono" -> ["Swiggy", "Zomato"]."""
    clean = canonical_platforms(text or "")
    found = [(m.start(), name) for name in PLATFORM_SPELLINGS
             for m in re.finditer(rf"(?<![\w]){re.escape(name)}(?![\w])", clean)]
    out: list[str] = []
    for _, name in sorted(found):
        if name not in out:
            out.append(name)
    return out


def read_yes_no(text: str) -> bool | None:
    """True for "haan, bana do", False for "nahi, khali rakho", None when it is neither or both."""
    if validate.is_yes(text):
        return True
    if validate.is_no(text):
        return False
    yes, no = bool(_YES_WORDS.search(text or "")), bool(_NO_WORDS.search(text or ""))
    return yes if yes != no else None


# ------------------------------------------------------------------ what Munshi says, in three ways of speaking
_HINGLISH = re.compile(r"(?i)\b(hai|hain|hoon|hun|mein|mai|aur|mera|meri|naam|haan|han|nahi|nahin|ka|ki|ke|se|"
                       r"karta|karti|kaam|ji|bana|do|dono|koi|chalata|chalati|wala|rakho)\b")
_ENGLISH = re.compile(r"(?i)\b(my|name|is|i|i'm|am|work|working|in|on|and|yes|no|please|the|drive|ride|for|"
                      r"none|thanks|sure|okay|call)\b")


def style(text: str) -> str:
    """'hi' for Devanagari, 'en' for plain English, 'hinglish' otherwise (the default, and for a lone name)."""
    if re.search(r"[ऀ-ॿ]", text or ""):
        return "hi"
    if _HINGLISH.search(text or ""):
        return "hinglish"
    return "en" if (text and script.english(text)) or _ENGLISH.search(text or "") else "hinglish"


LANGUAGE = {"hi": "hi-IN", "hinglish": "hi-IN", "en": "en-IN"}

SAY = {
    "name": {
        "hinglish": "Namaste! Main Munshi hoon, aapka hisaab rakhne wala. Aapka naam kya hai?",
        "hi": "नमस्ते! मैं मुंशी हूँ, आपका हिसाब रखने वाला। आपका नाम क्या है?",
        "en": "Hello! I am Munshi, I keep your hisaab. What is your name?"},
    "name_again": {
        "hinglish": "Naam samajh nahi aaya. Bas apna naam boliye, jaise 'Ravi'. Ya 'skip' boliye.",
        "hi": "नाम समझ नहीं आया। बस अपना नाम बोलिए, जैसे 'रवि'। या 'छोड़ो' बोलिए।",
        "en": "I did not catch your name. Just say your name, like 'Ravi', or say 'skip'."},
    "city": {
        "hinglish": "{hello}Aap kis sheher mein kaam karte hain?",
        "hi": "{hello}आप किस शहर में काम करते हैं?",
        "en": "{hello}Which city do you work in?"},
    "city_again": {
        "hinglish": "Ye sheher samajh nahi aaya. Sheher ka naam boliye, jaise Bengaluru, Delhi, Mumbai ya Pune.",
        "hi": "यह शहर समझ नहीं आया। शहर का नाम बोलिए, जैसे बेंगलुरु, दिल्ली, मुंबई या पुणे।",
        "en": "I did not catch the city. Say its name, like Bengaluru, Delhi, Mumbai or Pune."},
    "platforms": {
        "hinglish": "{city}, badhiya. Aap kin apps par kaam karte hain? Jaise Swiggy, Zomato, Uber, Rapido ya Blinkit.",
        "hi": "{city}, बढ़िया। आप किन ऐप्स पर काम करते हैं? जैसे स्विगी, ज़ोमैटो, उबर, रैपिडो या ब्लिंकिट।",
        "en": "{city}, great. Which apps do you work on? For example Swiggy, Zomato, Uber, Rapido or Blinkit."},
    "platforms_again": {
        "hinglish": "App ka naam samajh nahi aaya. Boliye jaise 'Swiggy aur Zomato', ya 'koi nahi'.",
        "hi": "ऐप का नाम समझ नहीं आया। बोलिए जैसे 'स्विगी और ज़ोमैटो', या 'कोई नहीं'।",
        "en": "I did not catch the app. Say something like 'Swiggy and Zomato', or 'none'."},
    "sample": {
        "hinglish": "{apps}Kya main aapke sheher aur apps ke hisaab se pichle 4 hafte ka sample hisaab bana doon, "
                    "taaki aap abhi se sawaal pooch sakein? Haan ya nahi?",
        "hi": "{apps}क्या मैं आपके शहर और ऐप्स के हिसाब से पिछले 4 हफ़्ते का सैंपल हिसाब बना दूँ, ताकि आप अभी से "
              "सवाल पूछ सकें? हाँ या नहीं?",
        "en": "{apps}Shall I make a sample book of the last 4 weeks for your city and apps, so you can ask "
              "questions right away? Yes or no?"},
    "sample_again": {
        "hinglish": "Bas haan ya nahi boliye: sample hisaab banaun?",
        "hi": "बस हाँ या नहीं बोलिए: सैंपल हिसाब बनाऊँ?",
        "en": "Just say yes or no: shall I make the sample book?"},
    "done_sample": {
        "hinglish": "Ho gaya{name}! Aapka khaata ban gaya, pichle 4 hafte ka sample hisaab bhi. Ab boliye, jaise "
                    "'aaj {app} se 1400 aaye'.",
        "hi": "हो गया{name}! आपका खाता बन गया, पिछले 4 हफ़्ते का सैंपल हिसाब भी। अब बोलिए, जैसे 'आज {app} से 1400 आए'।",
        "en": "Done{name}! Your book is ready, with a sample of the last 4 weeks. Now say something like "
              "'got 1400 from {app} today'."},
    "done_empty": {
        "hinglish": "Ho gaya{name}! Aapka khaata ban gaya. Ab boliye, jaise 'aaj {app} se 1400 aaye'.",
        "hi": "हो गया{name}! आपका खाता बन गया। अब बोलिए, जैसे 'आज {app} से 1400 आए'।",
        "en": "Done{name}! Your book is ready. Now say something like 'got 1400 from {app} today'."},
}


def _say(key: str, way: str, **fill) -> str:
    return SAY[key][way].format(**{k: v for k, v in fill.items()})


def _and(items: list[str], way: str) -> str:
    joiner = {"en": " and ", "hi": " और ", "hinglish": " aur "}[way]
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + joiner + items[-1]


# ------------------------------------------------------------------ the steps
def start(way: str = "hinglish") -> dict:
    """The first question, and the state the page sends back with each answer."""
    state = {"step": "name", "tries": 0, "way": way}
    return {"state": state, "say": _say("name", way), "language": LANGUAGE[way], "done": False}


def answer(state: dict, text: str) -> dict:
    """Read one answer and return the next question (or that the sign-up is complete).
    Returns {"state", "say", "language", "done", "heard"}: `heard` is what was understood, for the page."""
    state = dict(state or {})
    step = state.get("step", "name")
    if step not in STEPS:
        raise ValueError("unknown sign-up step")
    text = (text or "").strip()
    way = style(text) if text else state.get("way", "hinglish")
    state["way"] = way
    heard: dict = {}

    def ask(next_step: str, key: str, **fill) -> dict:
        state["tries"] = 0 if next_step != step else state.get("tries", 0) + 1
        state["step"] = next_step
        return {"state": state, "say": _say(key, way, **fill), "language": LANGUAGE[way], "done": False,
                "heard": heard}

    gave_up = state.get("tries", 0) + 1 >= MAX_TRIES
    if step == "name":
        name = None if _SKIP.search(text) else read_name(text)
        if not name and not _SKIP.search(text) and not gave_up:
            return ask("name", "name_again")
        state["name"] = name
        heard["name"] = name
        hello = {"en": f"Nice to meet you, {name}. ", "hi": f"{name} जी, आपसे मिलकर अच्छा लगा। ",
                 "hinglish": f"{name} ji, aapse milke accha laga. "}[way] if name else ""
        return ask("city", "city", hello=hello)
    if step == "city":
        city = read_city(text)
        if not city:
            return ask("city", "city_again")
        state["city"] = heard["city"] = city
        return ask("platforms", "platforms", city=city)
    if step == "platforms":
        apps = read_platforms(text)
        if not apps and not _NONE_OF_THEM.search(text) and not gave_up:
            return ask("platforms", "platforms_again")
        state["platforms"] = heard["platforms"] = apps
        said = {"en": f"{_and(apps, way)}, noted. ", "hi": f"{_and(apps, way)}, नोट कर लिया। ",
                "hinglish": f"{_and(apps, way)}, note kar liya. "}[way] if apps else ""
        return ask("sample", "sample", apps=said)
    # step == "sample"
    choice = read_yes_no(text)
    if choice is None and not gave_up:
        return ask("sample", "sample_again")
    state["sample"] = heard["sample"] = bool(choice)
    state["step"] = "done"
    return {"state": state, "say": "", "language": LANGUAGE[way], "done": True, "heard": heard}


def finish(conn, user_id: str, state: dict, today) -> dict:
    """Create the rider from a completed sign-up: their profile, and the sample book if they said yes.
    Returns {"rider": {...}, "added": n, "say", "language"}. An id that already exists is refused."""
    if state.get("step") != "done":
        raise ValueError("the sign-up is not complete")
    city = state.get("city")
    if city not in REGION_OF:
        raise ValueError("unknown city")
    apps = [a for a in state.get("platforms") or [] if a in validate.PLATFORMS]
    name = read_name(state.get("name") or "") if state.get("name") else None
    if not db.ensure_user(conn, user_id):
        raise ValueError("this rider id is already taken")
    db.set_profile(conn, user_id, name=name, city=city, platforms=apps)
    db.set_region(conn, user_id, REGION_OF[city])
    profile = demo_data.profile_for(city, apps, name)
    added = demo_data.seed(conn, user_id, today, profile) if state.get("sample") else 0
    way = state.get("way", "hinglish")
    app = apps[0] if apps else "Swiggy"
    greeting = {"en": f", {name}", "hi": f", {name} जी", "hinglish": f", {name} ji"}[way] if name else ""
    say = _say("done_sample" if added else "done_empty", way, name=greeting, app=app)
    return {"rider": {"name": name, "about": profile.about, "city": city, "platforms": apps},
            "added": added, "days": profile.days if added else 0, "say": say, "language": LANGUAGE[way]}


def load_state(raw: str | None) -> dict:
    """The state the page sent back. Small and checked: it comes from the browser."""
    if not raw:
        return {}
    if len(raw) > 2000:
        raise ValueError("sign-up state too long")
    try:
        state = json.loads(raw)
    except json.JSONDecodeError:
        raise ValueError("sign-up state is not JSON") from None
    if not isinstance(state, dict):
        raise ValueError("sign-up state is not an object")  # noqa: TRY004 (the endpoint answers ValueError)
    return state
