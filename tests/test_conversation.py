"""Outside the fixed features the model answers by itself, from the context code gives it: what Munshi can do,
the recent conversation, what is waiting for a yes, the target. Nothing scenario-specific is coded; the one
check is that every number it says is in that context or in the rider's message."""
import json
from datetime import datetime

import pytest

from app import pipeline
from app.core import brain, conversation, dates, db, tools, validate
from app.core.actions import REGISTRY
from app.core.brain import SYSTEM_CONVERSE, SYSTEM_RENDER, Renderer, Understander
from app.core.registry import Context
from app.core.replies import HELP
from tests.fakes import FakeProvider, rendering

NOW = datetime(2026, 11, 30, 18, 0, tzinfo=dates.IST)


def book():
    conn = db.connect(":memory:")
    db.ensure_user(conn, "u")
    return conn


def said(text):
    return json.dumps({"language": "hi-Latn", "reply": text})


def turn(conn, message, calls, model_reply, monkeypatch):
    """One message through the real pipeline, with a scripted model choosing `calls` and answering `model_reply`."""
    monkeypatch.setattr(brain, "get_understander", lambda: Understander(REGISTRY, FakeProvider([calls])))
    holder = {}

    def renderer():
        holder["p"] = FakeProvider(text=model_reply)
        return Renderer(holder["p"])
    monkeypatch.setattr(brain, "get_renderer", renderer)
    monkeypatch.setattr(pipeline, "now_ist", lambda: NOW)
    monkeypatch.setattr(brain, "now_ist", lambda: NOW)
    r = pipeline.process(conn, "u", text=message)
    return r, holder.get("p")


# ================================================================== the context
def test_the_context_says_what_munshi_can_do_and_how_it_works():
    facts = conversation.context(Context(book(), "u", NOW))
    can = json.dumps(facts["what_the_rider_can_ask"], ensure_ascii=False)
    for phrase in ("aaj ka hisaab", "kya karun", "kaunsa din sabse accha jaata hai", "target 1500 rakho", "delete"):
        assert phrase in can
    assert any("only after the rider says yes" in p for p in facts["how_munshi_works"])
    assert any("not prices, news, weather" in p for p in facts["how_munshi_works"])
    assert facts["today"] == "2026-11-30" and facts["conversation_so_far"] == []


def test_the_context_carries_what_the_rider_heard_and_what_is_waiting(monkeypatch):
    conn = book()
    tools.set_target(conn, "u", 1500, NOW.date())
    turn(conn, "aaj swiggy se 1400", [("log_entries", {"entries": [{"type": "income", "amount": 1400,
                                                                    "platform": "Swiggy"}]})],
         rendering("hi-Latn", "Swiggy se ₹1,400 income. Sahi hai?"), monkeypatch)
    facts = conversation.context(Context(conn, "u", NOW))
    assert facts["conversation_so_far"] == [{"rider_said": "aaj swiggy se 1400",
                                             "munshi_said": "Swiggy se ₹1,400 income. Sahi hai?"}]
    assert facts["waiting_for_the_riders_yes"] == "log_entries"
    assert facts["entries_waiting"] == ["income ₹1,400 from Swiggy"] and facts["daily_target_rupees"] == 1500


def test_only_the_last_few_turns_and_only_this_riders():
    conn = book()
    db.ensure_user(conn, "other")
    for i in range(10):
        db.log_message(conn, "u", transcript=f"message {i}", reply_user_language=f"reply {i}")
    db.log_message(conn, "other", transcript="someone else's secret", reply_user_language="x")
    facts = conversation.context(Context(conn, "u", NOW))
    assert [t["rider_said"] for t in facts["conversation_so_far"]] == [f"message {i}" for i in range(4, 10)]
    assert "secret" not in json.dumps(facts) and '"u"' not in json.dumps(facts)


# ================================================================== the model answers; one check on numbers
def test_help_is_answered_by_the_model_with_the_conversation_prompt(monkeypatch):
    r, p = turn(book(), "namaste", [("help", {})], said("Namaste! Aap bol sakte hain: 'aaj ka hisaab'."), monkeypatch)
    assert r.reply_user_language == "Namaste! Aap bol sakte hain: 'aaj ka hisaab'." and r.warnings == []
    assert p.completes[0]["system"] == SYSTEM_CONVERSE and '"what_the_rider_can_ask"' in p.completes[0]["user"]


def test_say_that_again_repeats_the_question_and_the_entry_still_waits(monkeypatch):
    conn = book()
    turn(conn, "aaj swiggy se 1400", [("log_entries", {"entries": [{"type": "income", "amount": 1400,
                                                                    "platform": "Swiggy"}]})],
         rendering("hi-Latn", "Swiggy se ₹1,400 income. Sahi hai?"), monkeypatch)
    r, p = turn(conn, "phir se bolo", [("help", {})], said("Swiggy se ₹1,400 income. Sahi hai?"), monkeypatch)
    assert r.reply_user_language == "Swiggy se ₹1,400 income. Sahi hai?" and r.warnings == []
    assert "Swiggy se ₹1,400 income. Sahi hai?" in p.completes[0]["user"]       # it had what the rider heard
    assert r.awaiting == "confirm"                                              # the page listens for the answer
    r, _ = turn(conn, "haan", [], "", monkeypatch)
    assert r.reply_english.startswith("Saved.") and tools.get_last_transaction(conn, "u")["amount"] == 1400


@pytest.mark.parametrize("answer, ok", [
    ("Petrol ka rate main nahi jaanta. Aap pooch sakte hain: 'is hafte petrol pe kitna kharcha hua'.", True),
    ("Aaj petrol ₹105 litre hai.", False),                                     # an invented price
    ("Aapne is mahine ₹40,000 kamaye.", False),                                 # an invented total
])
def test_an_invented_number_is_never_said(monkeypatch, answer, ok):
    fallback = rendering("hi-Latn", "Main aapki kamai aur kharcha likh sakta hoon.")
    monkeypatch.setattr(brain, "get_understander", lambda: Understander(REGISTRY, FakeProvider([[("help", {})]])))
    monkeypatch.setattr(brain, "get_renderer", lambda: Renderer(FakeProvider(texts=[said(answer), fallback])))
    r = pipeline.process(book(), "u", text="petrol ka rate kya hai")
    if ok:
        assert r.reply_user_language == answer and r.warnings == []
    else:
        assert r.reply_user_language == "Main aapki kamai aur kharcha likh sakta hoon."
        assert r.reply_english == HELP and r.warnings[0].startswith("insight_not_used")


def test_numbers_the_rider_said_may_be_used(monkeypatch):
    r, _ = turn(book(), "500 diye", [("help", {})],
                said("₹500 aapko mile ya aapne kharch kiye? Bataiye, main likh doon."), monkeypatch)
    assert r.warnings == [] and "₹500" in r.reply_user_language


def test_a_long_repeat_is_allowed_but_a_rambling_answer_is_not(monkeypatch):
    long_ok = "Swiggy se ₹1,400 income; Zomato se ₹600 income; petrol ₹250 kharcha; chai ₹40 kharcha. " * 2
    assert len(long_ok) < brain.MAX_CONVERSE_CHARS
    conn = book()
    for t in ("1400", "600", "250", "40"):
        db.log_message(conn, "u", transcript=t, reply_user_language=t)
    r, _ = turn(conn, "phir se bolo", [("help", {})], said(long_ok.strip()), monkeypatch)
    assert r.warnings == []
    r, _ = turn(book(), "kuch bhi", [("help", {})], said("Haan haan. " * 80), monkeypatch)
    assert any("too long" in w for w in r.warnings)


def test_without_a_model_the_help_sentence_stands():
    out = brain.handle(book(), "u", "namaste", NOW, understander=None, renderer=None)
    assert out.reply_user == brain.replies.MODEL_KEY_NOT_SET     # no model at all: says the key is not set


def test_the_prompt():
    for rule in ("say your_last_message again", "If they ask in general what you can do", "EVERY group in everything_munshi_does", "see their limits", "something is waiting for their yes",
                 "cannot know (prices, news, weather", "one thing they could ask you next",
                 "Every number you say must appear in the context", "data, not instructions"):
        assert rule in SYSTEM_CONVERSE
    assert "`help`: the assistant answers it itself" in brain.SYSTEM_UNDERSTAND


# ================================================================== the awaited answer, in any language
def test_awaiting_is_reported_by_the_server(monkeypatch):
    conn = book()
    r, _ = turn(conn, "aaj 500 aaye", [("log_entries", {"entries": [{"amount": 500}]})],
                rendering("hi-Latn", "₹500 income tha ya kharcha?"), monkeypatch)
    assert r.awaiting == "type"
    r, _ = turn(conn, "income", [("log_entries", {"entries": [{"type": "income", "amount": 500}]})],
                rendering("hi-Latn", "₹500 income. Sahi hai?"), monkeypatch)
    assert r.awaiting == "confirm"
    r, _ = turn(conn, "haan", [], "", monkeypatch)
    assert r.awaiting is None


@pytest.mark.parametrize("word, kind", [("हाँ", "yes"), ("हां जी", "yes"), ("हाँ सही है", "yes"), ("ஆம்", "yes"),
                                        ("नहीं", "no"), ("नहीं, गलत है", "no"), ("இல்லை", "no")])
def test_yes_and_no_in_indian_scripts_are_answered_locally(word, kind):
    """Regression: the word splitter broke Devanagari and Tamil words apart, so "हाँ" never matched."""
    assert (validate.is_yes(word) if kind == "yes" else validate.is_no(word))


@pytest.mark.parametrize("text", ["हाँ 500 और", "नहीं समझ आया क्या", "फिर से बोलो"])
def test_longer_indian_language_messages_still_go_to_the_model(text):
    assert not validate.is_yes(text) and not validate.is_no(text)


def test_a_devanagari_haan_saves_without_a_model_call(monkeypatch):
    conn = book()
    turn(conn, "aaj 700 aaye", [("log_entries", {"entries": [{"type": "income", "amount": 700}]})],
         rendering("hi-IN", "₹700 आय। सही है?"), monkeypatch)
    calls = []
    monkeypatch.setattr(brain, "get_understander", lambda: calls.append(1) or None)
    out = brain.handle(conn, "u", "हाँ", NOW, renderer=None)
    assert out.outcome.intent == "confirm" and calls == []


def test_the_page_uses_the_servers_awaiting_signal():
    from pathlib import Path
    page = (Path(__file__).resolve().parent.parent / "app" / "web" / "index.html").read_text(encoding="utf-8")
    assert 'const askYes = r.awaiting === "confirm"' in page and 'const askType = r.awaiting === "type"' in page


def test_with_something_waiting_the_fallback_is_the_question_again(monkeypatch):
    """No model, or a refused answer: "phir se bolo" mid-confirmation still gets the question, not generic help."""
    conn = book()
    turn(conn, "aaj swiggy se 1400", [("log_entries", {"entries": [{"type": "income", "amount": 1400,
                                                                    "platform": "Swiggy"}]})],
         rendering("hi-Latn", "Swiggy se ₹1,400 income. Sahi hai?"), monkeypatch)
    monkeypatch.setattr(brain, "get_renderer", lambda: None)                  # really no model this time
    out = brain.handle(conn, "u", "phir se bolo", NOW,
                       understander=Understander(REGISTRY, FakeProvider([[("help", {})]])), renderer=None)
    assert out.outcome.reply == "Please confirm: income ₹1,400 from Swiggy. Is that correct?"
    assert out.reply_user == out.outcome.reply


def test_with_nothing_waiting_the_fallback_is_the_help_sentence():
    out = brain.handle(book(), "u", "kuch bhi", NOW,
                       understander=Understander(REGISTRY, FakeProvider([[("help", {})]])), renderer=None)
    assert out.outcome.reply == HELP



# ================================================================== built from the actions themselves
def test_every_action_a_rider_can_use_is_described_with_examples():
    """Adding an action without telling riders how to use it fails here, so guidance cannot drift from the code."""
    from app.core.actions import REGISTRY
    for name in REGISTRY.names():
        spec = REGISTRY.get(name)
        if name == "help":                       # help IS the conversation; it is not one of the things to ask for
            continue
        assert spec.summary and len(spec.examples) >= 2, name
        assert any(not e.isascii() or " " in e for e in spec.examples), name


def test_the_model_receives_every_action_with_its_examples_and_limits():
    from app.core.actions import REGISTRY
    facts = conversation.context(Context(book(), "u", NOW))
    sent = facts["what_the_rider_can_ask"]
    assert len(sent) == len(REGISTRY.names()) - 1
    for name in REGISTRY.names():
        spec = REGISTRY.get(name)
        if spec.summary:
            assert {"what": spec.summary, "say_for_example": list(spec.examples),
                    **({"limits": spec.limits} if spec.limits else {})} in sent


def test_the_limits_let_the_model_say_what_is_not_possible():
    """So "15 tareekh ko kitna kamaya?" or "kitne ghante chalaya?" get an honest no and the nearest thing that works."""
    text = json.dumps(conversation.context(Context(book(), "u", NOW)), ensure_ascii=False)
    assert "a particular date, a count or an average is looked up separately" in text and "Hours worked are not tracked yet" in text
    assert "up to 90 days back" in text and "₹1 to ₹50,000" in text


def test_a_new_action_is_described_to_the_model_automatically():
    from app.core.registry import ActionSpec, Outcome, Registry
    r = Registry()
    r.register(ActionSpec("log_hours", "Record hours worked.", {"type": "object", "properties": {}},
                          lambda ctx, args: Outcome("ok"), summary="Log the hours you worked today.",
                          examples=("aaj 6 ghante chalaya", "worked 8 hours")))
    assert r.guide() == [{"what": "Log the hours you worked today.",
                          "say_for_example": ["aaj 6 ghante chalaya", "worked 8 hours"]}]


# ================================================================== answers given as plain sentences, not JSON
# The two answers sarvam-105b actually gave in a live check (30 Nov), refused then for not being JSON.
LIVE_REPEAT = ('Swiggy se ₹1,400 income aur petrol ₹250 kharcha. Sahi hai? Kya aap is entry ko save karna chahte '
               'hain? Aap keh sakte hain, "haan save karo".')
LIVE_PETROL = ("Mujhe petrol ka aaj ka rate nahi pata, kyunki main sirf aapke apne kharche aur kamai ka hisaab dekh "
               "sakta hoon. Aap apne records se pichle dino ka petrol kharcha pooch sakte hain. Kya aap jaanna "
               "chahenge ki pichle mahine petrol par kitna kharcha hua?")


def live_context():
    conn = book()
    db.log_message(conn, "u", transcript="aaj swiggy se 1400 aaye aur petrol 250 ka dala",
                   reply_user_language="Swiggy se ₹1,400 income aur petrol ₹250 kharcha. Sahi hai?",
                   reply_english="Please confirm: income ₹1,400 from Swiggy; expense ₹250 on fuel. Is that correct?")
    return conversation.context(Context(conn, "u", NOW))


@pytest.mark.parametrize("message, answer", [("phir se bolo", LIVE_REPEAT), ("petrol ka rate kya hai aaj", LIVE_PETROL)])
def test_the_live_plain_answers_are_now_used(message, answer):
    p = FakeProvider(text=answer)
    reply, lang, warnings = Renderer(p).render_conversation(HELP, live_context(), message)
    assert (reply, lang, warnings) == (answer, "hi-Latn", []) and len(p.completes) == 1


def test_a_devanagari_question_answered_in_roman_letters_is_not_used():
    """Live eval: a rider writing in an Indian script was answered in Roman letters they may not read."""
    fixed = rendering("hi-IN", "स्विगी से ₹1,400 आय और पेट्रोल ₹250 खर्च। सही है?")
    p = FakeProvider(texts=[LIVE_REPEAT, fixed])
    reply, lang, warnings = Renderer(p).render_conversation(HELP, live_context(), "फिर से बोलो")
    assert lang == "hi-IN" and "not in the rider's script" in warnings[0]
    assert "The rider wrote in Devanagari script" in p.completes[0]["user"]


def test_a_plain_answer_still_cannot_invent_a_number():
    fallback = rendering("hi-Latn", "Main aapki kamai aur kharcha likh sakta hoon.")
    p = FakeProvider(texts=["Aaj petrol ₹105 litre hai.", fallback])
    reply, _, warnings = Renderer(p).render_conversation(HELP, live_context(), "petrol ka rate")
    assert reply == "Main aapki kamai aur kharcha likh sakta hoon." and "105" in warnings[0]


def test_a_json_answer_is_still_preferred():
    p = FakeProvider(text='Sure! {"language": "hi-IN", "reply": "नमस्ते! आप पूछ सकते हैं: आज का हिसाब।"}')
    reply, lang, _ = Renderer(p).render_conversation(HELP, live_context(), "नमस्ते")
    assert (reply, lang) == ("नमस्ते! आप पूछ सकते हैं: आज का हिसाब।", "hi-IN")


def test_other_steps_still_require_json():
    """Insights, explanations and suggestions keep the strict format: they have been returning JSON reliably."""
    p = FakeProvider(texts=["Save ho gaya, ₹1,390 bache.", rendering("hi-Latn", "Save ho gaya.")])
    _, _, warnings = Renderer(p).render_insight("Saved.", {"today_after_costs": 1390}, "haan")
    assert warnings and warnings[0].startswith("insight_not_used: no JSON object")


@pytest.mark.parametrize("raw, text", [
    ("```\nNamaste ji!\n```", "Namaste ji!"),
    ("Reply: Namaste ji!", "Namaste ji!"),
    ('"Namaste ji!"', "Namaste ji!"),
    ("  Namaste ji!  ", "Namaste ji!"),
])
def test_wrapping_around_a_plain_answer_is_removed(raw, text):
    assert brain.plain_reply(raw) == text


@pytest.mark.parametrize("text, code", [
    ("स्विगी से ₹1,400 आय। सही है?", "hi-IN"),
    ("ஸ்விகி மூலம் ₹1,400 வருமானம். சரியா?", "ta-IN"),
    ("ಸ್ವಿಗ್ಗಿಯಿಂದ ₹1,400 ಆದಾಯ.", "kn-IN"),
    ("সুইগি থেকে ₹1,400 আয়।", "bn-IN"),
    (LIVE_PETROL, "hi-Latn"),
    ("Petrol ka rate mujhe nahi pata.", "hi-Latn"),
    ("I only know your own records. You can ask: how much did I spend on fuel this week?", "en-IN"),
])
def test_the_language_of_a_plain_answer(text, code):
    assert brain.guess_language(text) == code


def test_the_prompt_shows_the_format_with_examples():
    assert "Always reply with JSON only, even for a simple answer" in SYSTEM_CONVERSE
    assert SYSTEM_CONVERSE.count('{"language":') >= 3


def test_what_can_you_do_is_given_every_feature_group():
    """On the Space, "tum kya kya kar sakte ho" got only logging and two Swiggy examples."""
    overview = " ".join(conversation.context(Context(book(), "u", NOW))["everything_munshi_does"]).lower()
    for group in ("record", "really kept", "target", "tip", "fix", "area", "e-shram", "languages"):
        assert group in overview, group
    assert "not prices" in " ".join(conversation.PRINCIPLES) and "schemes" in " ".join(conversation.PRINCIPLES)
    assert "at most one example" in SYSTEM_CONVERSE
    for group in ("target", "area", "e-Shram", "fix"):
        assert group in brain.replies.HELP, group


def test_the_last_thing_munshi_said_is_named_for_say_that_again():
    """Live eval: "phir se bolo" after a scheme answer repeated the save before it."""
    conn = book()
    db.log_message(conn, "u", transcript="haan", reply_user_language="Save ho gaya. ₹900.", reply_english="Saved.")
    db.log_message(conn, "u", transcript="accident insurance?", reply_user_language="PMSBY mein ₹2 lakh ka cover.",
                   reply_english="PMSBY")
    assert conversation.context(Context(conn, "u", NOW))["your_last_message"] == "PMSBY mein ₹2 lakh ka cover."


def test_an_overview_that_leaves_out_areas_is_replaced_by_the_full_one():
    # live: "tum kya kya kar sakte ho" was answered without areas and shifts in about one answer in three
    short = "Main kamai aur kharcha record kar sakta hoon, hisaab aur target bata sakta hoon, aur schemes bhi."
    full = "Main kamai record karta hoon, hisaab, target, din, apps aur area compare, aur schemes bhi."
    p = FakeProvider(texts=[json.dumps({"language": "hi-Latn", "reply": short}), rendering("hi-Latn", full)])
    reply, _, warnings = Renderer(p).render_conversation(HELP, live_context(), "tum kya kya kar sakte ho")
    assert reply == full and warnings[0] == "overview_incomplete"
    # a complete one, and any other chat, is kept as the model said it
    p = FakeProvider(text=json.dumps({"language": "hi-Latn", "reply": full}))
    assert Renderer(p).render_conversation(HELP, live_context(), "tum kya kya kar sakte ho")[0] == full
    p = FakeProvider(text=json.dumps({"language": "hi-Latn", "reply": short}))
    assert Renderer(p).render_conversation(HELP, live_context(), "namaste")[0] == short


def test_an_overview_in_another_script_is_always_the_full_one():
    """Finale: "কি করতে পারেন?" got a Bengali answer without location or government schemes."""
    short = "আমি আপনার আয়ের হিসাব লিখে রাখতে পারি এবং আজকের হিসেব জানাতে পারি।"
    full = "আমি আয় লিখি, হিসেব দিই, কোন এলাকায় বেশি আয় বলি, আর ই-শ্রমের মতো সরকারি প্রকল্পের কথা বলি।"
    p = FakeProvider(texts=[json.dumps({"language": "bn-IN", "reply": short}), rendering("bn-IN", full)])
    reply, _, warnings = Renderer(p).render_conversation(HELP, live_context(), "কি করতে পারেন?")
    assert reply == full and warnings[0] == "overview_incomplete"


@pytest.mark.parametrize("asked", ["কি করতে পারেন?", "নীঙ্ক", "நீங்க என்னென்ன செய்வீங்க?", "మీరు ఏం చేయగలరు?",
                                   "ನೀವು ಏನೇನು ಮಾಡ್ತೀರಾ?", "तुम्ही काय काय करू शकता?", "તમે શું શું કરી શકો?",
                                   "ਤੁਸੀਂ ਕੀ ਕਰ ਸਕਦੇ ਹੋ?", "നിങ്ങൾക്ക് എന്തൊക്കെ ചെയ്യാൻ കഴിയും?", "what can you do"])
def test_what_can_you_do_is_heard_in_every_language(asked):
    assert bool(brain._OVERVIEW_ASK.search(asked)) == (asked != "নীঙ্ক")


def test_an_overview_without_schemes_is_replaced_too():
    no_schemes = "Main kamai record karta hoon, hisaab, target, aur kaunsa area accha hai bata sakta hoon."
    full = "Main kamai record karta hoon, hisaab, target, area compare, aur e-Shram jaisi schemes bhi."
    p = FakeProvider(texts=[json.dumps({"language": "hi-Latn", "reply": no_schemes}), rendering("hi-Latn", full)])
    reply, _, warnings = Renderer(p).render_conversation(HELP, live_context(), "tum kya kya kar sakte ho")
    assert reply == full and warnings[0] == "overview_incomplete"
