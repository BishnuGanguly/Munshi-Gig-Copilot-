"""The pipeline's understanding and wording, tested against a fake provider that speaks our own interface.
The tests pin down what the code does with whatever a model returns - including output that invents numbers.
Vendor wire formats are tested separately (tests/test_llm_*.py)."""
import base64
import json
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.core import brain, dates, db, tools
from app.core.actions import REGISTRY
from app.core.brain import Renderer, Understander, preprocess, speakable
from app.errors import LlmUnavailableError
from app.main import create_app
from tests.audio_helpers import make_audio
from tests.fakes import FakeProvider, rendering

NOW = datetime(2026, 11, 25, 10, 0, tzinfo=dates.IST)


def router_for(calls):
    provider = FakeProvider(turns=[calls])
    return Understander(REGISTRY, provider), provider


def renderer_for(language="hi-IN", reply="theek hai"):
    provider = FakeProvider(text=rendering(language, reply))
    return Renderer(provider), provider


@pytest.fixture
def chat():
    conn = db.connect(":memory:")
    db.ensure_user(conn, "u")

    def say(text, **kw):
        return brain.handle(conn, "u", text, NOW, **kw)

    say.conn = conn
    return say


def saved(chat):
    return [dict(r) for r in chat.conn.execute("SELECT type, amount, category, platform FROM transactions")]


# ---------------------------------------------------------------- what we deliberately keep in code
@pytest.mark.parametrize("raw,expected", [
    ("आज मैं दो सौ पचास रुपए का बचत किया", "आज मैं 250 रुपए का बचत किया"),
    ("zomato se dedh hazaar mile", "Zomato se 1500 mile"),
    ("saadhe teen sau kharcha", "350 kharcha"),
    ("१४०० आए", "1400 आए"),
    ("इन்று 1400 கிடைத்தது", "इन்று 1400 கிடைத்தது"),
])
def test_amounts_become_digits_before_the_model_sees_them(raw, expected):
    """Arithmetic stays in code: deterministic, free, and it is what lets the number guard work."""
    assert preprocess(raw) == expected


def test_confirmations_never_reach_the_model(chat):
    r, api = router_for([("log_entries", {"entries": [{"type": "income", "amount": 500}]})])
    chat("500 aaya", understander=r)
    calls_before = len(api.chooses)
    out = chat("haan theek hai", understander=r)                     # yes, in Hinglish
    assert out.outcome.reply.startswith("Saved")
    assert len(api.chooses) == calls_before                   # no round-trip for the commonest message
    assert saved(chat)[0]["amount"] == 500


def test_no_discards_locally(chat):
    r, api = router_for([("log_entries", {"entries": [{"type": "expense", "amount": 250, "category": "fuel"}]})])
    chat("250 petrol", understander=r)
    n = len(api.chooses)
    assert "discarded" in chat("nahi", understander=r).outcome.reply
    assert len(api.chooses) == n and saved(chat) == []


def test_yes_with_nothing_pending(chat):
    r, api = router_for([])
    assert chat("yes", understander=r).outcome.reply.startswith("There is nothing")
    assert api.requests == []


# ---------------------------------------------------------------- the model understands, our code executes
def test_regional_language_logging_end_to_end(chat):
    r, _ = router_for([("log_entries", {"entries": [{"type": "income", "amount": 1400, "platform": "Swiggy"}]})])
    rend, rapi = renderer_for("ta-IN", "இன்று ₹1,400 வரவு Swiggy. சரியா?")
    out = chat("இன்று ஸ்விக்கியில் 1400 ரூபாய் கிடைத்தது", understander=r, renderer=rend)
    assert "Please confirm: income ₹1,400 from Swiggy" in out.outcome.reply      # our English fact
    assert out.reply_user == "இன்று ₹1,400 வரவு Swiggy. சரியா?"                  # rendered for the rider
    assert out.reply_language == "ta-IN" and saved(chat) == []                   # still unconfirmed
    assert "இன்று ஸ்விக்கியில் 1400" in rapi.completes[0]["user"]


def test_no_translation_call_is_made(chat):
    """The rider's words go to the model as they are - there is no to_english hop any more."""
    r, api = router_for([("query_summary", {"kind": "earnings", "period": "this_week"})])
    chat("इस हफ़्ते कितना कमाया", understander=r, renderer=None)
    sent = api.chooses[0]["user"]
    assert "इस हफ़्ते कितना कमाया" in sent


def test_a_correction_while_pending_replaces_it(chat):
    r1, _ = router_for([("log_entries", {"entries": [{"type": "expense", "amount": 250, "category": "fuel"}]})])
    chat("250 ka petrol", understander=r1)
    r2, api2 = router_for([("log_entries", {"entries": [{"type": "expense", "amount": 300, "category": "fuel"}],
                                             "replace_waiting": True})])
    out = chat("250 nahi 300 tha", understander=r2)
    assert "₹250" not in out.outcome.reply
    assert "₹300" in out.outcome.reply
    assert "An action is already waiting" in api2.chooses[0]["user"]   # the model is told
    chat("haan")
    assert saved(chat)[0]["amount"] == 300


def test_target_flow(chat):
    r, _ = router_for([("set_target", {"amount": 1500})])
    assert "₹1,500" in chat("roz 1500 kamana hai", understander=r).outcome.reply
    chat("haan")
    assert tools.get_target(chat.conn, "u", NOW.date()) == 1500


def test_invented_amounts_are_still_dropped(chat):
    r, _ = router_for([("log_entries", {"entries": [{"type": "income", "amount": 9999}]})])
    out = chat("Swiggy ka paisa aaya", understander=r)
    assert "9,999" not in out.outcome.reply and saved(chat) == []


def test_without_a_model_it_says_so_rather_than_guessing(chat):
    out = chat("कुछ भी", understander=None, renderer=None)
    assert out.outcome.intent == "unknown" and "understanding_unavailable" in out.warnings


# ---------------------------------------------------------------- the renderer, and the number guard
def test_render_asks_for_a_rewording_and_nothing_else():
    rend, provider = renderer_for()
    rend.render("Saved. Today's profit is ₹350.", "250 ka petrol")
    req = provider.requests[0]
    assert req["kind"] == "complete" and "tools" not in req          # rewording is not a tool call
    assert req["system"] == brain.SYSTEM_RENDER and "language and script the rider used" in req["system"]
    assert "250 ka petrol" in req["user"] and "Saved. Today's profit is ₹350." in req["user"]


def test_render_cannot_invent_a_number():
    """The whole point: the model words our sentence, it does not state figures."""
    rend, _ = renderer_for("hi-IN", "आज का मुनाफ़ा ₹9,999 है")
    reply, lang, warnings = rend.render("Saved. Today's profit is ₹350.", "250 ka petrol")
    assert reply == "Saved. Today's profit is ₹350."            # English kept
    assert lang == "en-IN" and warnings[0].startswith("reply_numbers_invented")


def test_render_may_keep_our_numbers():
    rend, _ = renderer_for("hi-IN", "सेव हो गया। आज का मुनाफ़ा ₹350 है।")
    reply, lang, warnings = rend.render("Saved. Today's profit is ₹350.", "250 का पेट्रोल")
    assert reply == "सेव हो गया। आज का मुनाफ़ा ₹350 है।" and lang == "hi-IN" and warnings == []


def test_render_normalises_native_digits():
    rend, _ = renderer_for("hi-IN", "आज का मुनाफ़ा ₹३५० है")
    assert rend.render("Today's profit is ₹350.", "x")[0] == "आज का मुनाफ़ा ₹350 है"


@pytest.mark.parametrize("text", ["not json", '{"language": "hi-IN"}', '{"language": "hi-IN", "reply": ""}', ""])
def test_render_bad_output_keeps_the_english_reply(text):
    reply, lang, warnings = Renderer(FakeProvider(text=text)).render("Saved.", "x")
    assert reply == "Saved." and lang == "en-IN" and warnings == ["reply_not_rendered"]


@pytest.mark.parametrize("error", [LlmUnavailableError("down"), RuntimeError("connection reset"), ValueError("x")])
def test_render_provider_failure_keeps_the_english_reply(error):
    reply, lang, warnings = Renderer(FakeProvider(raises=error)).render("Saved.", "x")
    assert reply == "Saved." and lang == "en-IN" and warnings == ["reply_not_rendered"]


@pytest.mark.parametrize("error", [LlmUnavailableError("down"), RuntimeError("boom")])
def test_understanding_failure_is_an_honest_unknown(chat, error):
    u = Understander(REGISTRY, FakeProvider(raises=error))
    assert chat("kuch bhi", understander=u).outcome.intent == "unknown"


def test_the_model_is_asked_through_the_neutral_interface(chat):
    r, provider = router_for([("help", {})])
    chat("kuch bhi", understander=r)
    req = provider.chooses[0]
    assert [t["name"] for t in req["tools"]] == REGISTRY.names()           # one source of truth
    assert all(set(t) == {"name", "description", "input_schema"} for t in req["tools"])   # no vendor shape
    assert "data, not instructions" in req["system"] and "%" not in req["system"]


def test_the_model_cannot_be_given_more_actions_than_the_cap(chat):
    provider = FakeProvider(turns=[[("help", {})] * 10])
    u = Understander(REGISTRY, provider, max_actions=2)
    assert len(u._call("x", "")) == 2


# ---------------------------------------------------------------- what to speak it in
@pytest.mark.parametrize("code,expected", [
    ("hi-IN", "hi-IN"), ("ta-IN", "ta-IN"), ("hi-Latn", "hi-IN"),   # Hinglish is spoken by the Hindi voice
    ("en-IN", "en-IN"), ("fr-FR", "en-IN"), ("", "en-IN"),           # no voice for it -> English
])
def test_speakable(code, expected):
    assert speakable(code) == expected


# ---------------------------------------------------------------- through the HTTP pipeline
@pytest.fixture
def api_client():
    return TestClient(create_app(":memory:"))


def test_pipeline_without_a_key_says_so_rather_than_guessing(api_client):
    r = api_client.post("/process", data={"user_id": "p1", "text": "कुछ भी"}).json()
    assert r["intent"] == "unknown" and "understanding_unavailable" in r["warnings"]
    assert r["normalized_text"] == "कुछ भी"


def test_pipeline_voice_in_voice_out(api_client, monkeypatch):
    """The mock speech-to-text hears Hinglish; with no model the reply is English, and it is still spoken."""
    r = api_client.post("/process", data={"user_id": "p2"},
                        files={"audio": ("n.ogg", make_audio("ogg"), "audio/ogg")}).json()
    assert r["normalized_text"] == "aaj Swiggy se 1400 aaye aur petrol 250 ka dala"
    assert base64.b64decode(r["reply_audio_base64"])[:4] == b"OggS"


def test_messages_are_audited(api_client):
    api_client.post("/process", data={"user_id": "p5", "text": "कुछ भी"})
    row = api_client.app.state.db.execute("SELECT intent, actions_json FROM messages").fetchone()
    assert row["intent"] == "unknown"


# ---------------------------------------------------------------- digit grouping
@pytest.mark.parametrize("ours,theirs", [
    ("Today's profit is ₹1,400.", "Aaj ka munafa 1400 hai"),      # we grouped, the model did not
    ("Today's profit is ₹1400.", "Aaj ka munafa ₹1,400 hai"),     # the model grouped, we did not
    ("income ₹1,25,000", "aamdani ₹125000"),                      # Indian grouping
])
def test_grouping_differences_are_not_treated_as_invented_numbers(ours, theirs):
    """Regression: `1,400` and `1400` are the same figure. Comparing them naively rejected good
    renderings and left riders reading English."""
    rend, _ = renderer_for("hi-Latn", theirs)
    reply, _, warnings = rend.render(ours, "kitna hua")
    assert reply == theirs and warnings == []


def test_grouping_does_not_hide_a_real_invention():
    rend, _ = renderer_for("hi-Latn", "Aaj ka munafa 1,500 hai")
    assert rend.render("Today's profit is ₹1,400.", "kitna hua")[2][0].startswith("reply_numbers_invented")


def test_a_grouped_amount_in_the_transcript_is_grounded(chat):
    r, _ = router_for([("log_entries", {"entries": [{"type": "income", "amount": 1400, "platform": "Swiggy"}]})])
    assert "₹1,400" in chat("Swiggy se 1,400 aaye", understander=r).outcome.reply


# ---------------------------------------------------------------- regression: yes/no must not swallow the model's messages
def test_a_sentence_containing_nahi_reaches_the_model_and_does_not_discard_the_pending_entry(chat):
    """Regression. `is_no` used to match ANY short sentence containing a refusal word, so "kuch samajh nahi
    aaya" was answered locally - and with an entry pending it silently discarded the rider's entry."""
    r1, _ = router_for([("log_entries", {"entries": [{"type": "expense", "amount": 250, "category": "fuel"}]})])
    chat("250 ka petrol", understander=r1)
    assert tools.get_pending(chat.conn, "u", NOW) is not None
    r2, api = router_for([("help", {})])
    out = chat("kuch samajh nahi aaya", understander=r2)
    assert len(api.chooses) == 1 and out.outcome.intent == "help"          # the model saw it
    assert tools.get_pending(chat.conn, "u", NOW) is not None              # and the entry survived


def test_cancel_my_last_entry_is_a_delete_request_not_a_refusal(chat):
    r1, _ = router_for([("log_entries", {"entries": [{"type": "income", "amount": 500}]})])
    chat("500 aaya", understander=r1)
    chat("haan")
    r2, api = router_for([("delete_entry", {})])
    out = chat("cancel my last entry", understander=r2)
    assert len(api.chooses) == 1 and "Delete the last entry" in out.outcome.reply


# ---------------------------------------------------------------- regression: "yes" while the type is still unknown
def test_yes_while_awaiting_the_type_asks_again_instead_of_crashing(chat):
    """Regression. When the rules were deleted, nothing stopped a bare "haan" from committing an entry whose
    type was still unknown, and the database rejected it (NOT NULL on transactions.type): a 500 in a demo."""
    r, api = router_for([("log_entries", {"entries": [{"amount": 500}]})])
    assert chat("500", understander=r).outcome.reply == "Was ₹500 income or an expense?"
    n = len(api.chooses)
    out = chat("haan", understander=r)
    assert out.outcome.reply == "Was ₹500 income or an expense?" and out.outcome.intent == "clarify"
    assert len(api.chooses) == n                                     # answered locally
    assert saved(chat) == [] and tools.get_pending(chat.conn, "u", NOW)["awaiting"] == "type"


def test_the_type_answer_then_goes_to_the_model_which_completes_the_entry(chat):
    r1, _ = router_for([("log_entries", {"entries": [{"amount": 500}]})])
    chat("500", understander=r1)
    r2, _ = router_for([("log_entries", {"entries": [{"type": "expense", "amount": 500, "category": "fuel"}]})])
    assert "Please confirm: expense ₹500 on fuel" in chat("petrol tha", understander=r2).outcome.reply
    chat("haan")
    assert saved(chat)[0]["type"] == "expense"


def test_only_the_waiting_entry_s_amount_counts_as_already_said(chat):
    """The exemption is narrow: an amount from the entry still waiting is grounded; any other number the
    rider did not say is still refused."""
    r1, _ = router_for([("log_entries", {"entries": [{"amount": 500}]})])
    chat("500", understander=r1)
    r2, _ = router_for([("log_entries", {"entries": [{"type": "expense", "amount": 900, "category": "fuel"}]})])
    out = chat("petrol tha", understander=r2)
    assert "₹900" not in out.outcome.reply and saved(chat) == []


def test_the_model_is_told_what_the_waiting_entry_contains(chat):
    r1, _ = router_for([("log_entries", {"entries": [{"amount": 500, "platform": "Swiggy"}]})])
    chat("500 swiggy", understander=r1)
    r2, api = router_for([("help", {})])
    chat("kharcha tha", understander=r2)
    sent = api.chooses[0]["user"]
    assert "waiting entry: 500 rupees" in sent and "platform Swiggy" in sent
    assert "just asked whether that was income or an expense" in sent


def test_with_no_model_the_reply_says_key_not_set_not_could_not_understand(chat):
    """The organisers start the app without keys. 'I could not understand' reads as the product failing;
    the honest reason is that no model key is set."""
    out = chat("aaj swiggy se 1400 aaye", understander=None, renderer=None)
    assert "key is not set" in out.outcome.reply and "could not understand" not in out.outcome.reply
    assert out.outcome.intent == "unknown" and "understanding_unavailable" in out.warnings


def test_with_a_model_that_fails_the_reply_is_still_could_not_understand(chat):
    out = chat("kuch bhi", understander=Understander(REGISTRY, FakeProvider(raises=RuntimeError("down"))),
               renderer=None)
    assert "could not understand" in out.outcome.reply and "key" not in out.outcome.reply


def test_a_model_that_chooses_no_action_hands_the_message_to_help(chat):
    """Live eval: "क्या कहा आपने, फिर से बोलिए" came back with no tool call and the rider heard "I could not
    understand". Now help answers it from the conversation."""
    out = chat("kuch bhi", understander=Understander(REGISTRY, FakeProvider(turns=[[]])), renderer=None)
    assert out.outcome.intent == "help" and "no_action_chosen" in out.warnings
    assert out.outcome.facts_for == "conversation"


# ---------------------------------------------------------------- reading the rewording out of a model's reply
from app.core.brain import parse_render  # noqa: E402

GOOD = '{"language": "hi-Latn", "reply": "Save ho gaya. Aaj ka munafa ₹350 hai."}'


@pytest.mark.parametrize("raw", [
    GOOD,
    "```json\n" + GOOD + "\n```",                                              # a code fence
    "Here you go:\n" + GOOD,                                                   # a lead-in
    GOOD + "\n\nI kept the number as it was {350}.",                           # trailing remark with braces
    "The format is {language, reply}. The rider wrote Hinglish.\n" + GOOD,     # reasoning with stray braces
    '{"language": "x", "reply": "<the rewritten reply>"}\n' + GOOD,            # the template echoed first
    "  \n" + GOOD + "  \n",
])
def test_the_rewording_is_found_whatever_surrounds_it(raw):
    """Regression for a live failure: the old parser took everything from the first { to the last }, so one
    stray brace anywhere in a reasoning model's output made the whole reply unparseable."""
    body, problem = parse_render(raw)
    assert problem == "" and body["reply"] == "Save ho gaya. Aaj ka munafa ₹350 hai." and body["language"] == "hi-Latn"


def test_an_answer_wrapped_in_a_list_is_still_found():
    assert parse_render('[{"language": "hi-IN", "reply": "x"}]')[0]["reply"] == "x"


def test_the_last_real_answer_wins_over_an_earlier_draft():
    raw = '{"language": "hi-IN", "reply": "first try"} on reflection {"language": "hi-Latn", "reply": "final"}'
    assert parse_render(raw)[0]["reply"] == "final"


@pytest.mark.parametrize("raw,why", [
    ("", "empty reply"), ("   \n ", "empty reply"), (None, "empty reply"),
    ("Save ho gaya. Aaj ka munafa ₹350 hai.", "no JSON object"),               # plain text, no JSON at all
    ('{"language": "hi-IN"}', "no usable 'reply'"),
    ('{"language": "hi-IN", "reply": ""}', "no usable 'reply'"),
    ('{"language": "hi-IN", "reply": "<the rewritten reply>"}', "no usable 'reply'"),   # only the template
    ('{"language": "hi-IN", "reply": 350}', "no usable 'reply'"),
    ('{"reply": "unterminated', "no JSON object"),
])
def test_each_failure_says_why(raw, why):
    body, problem = parse_render(raw)
    assert body is None and why in problem


def test_the_renderer_records_what_the_model_said_and_why_it_was_not_used(caplog):
    r = Renderer(FakeProvider(text="Save ho gaya."))
    with caplog.at_level("WARNING", logger="munshi.brain"):
        reply, lang, warnings = r.render("Saved.", "kitna hua")
    assert (reply, lang, warnings) == ("Saved.", "en-IN", ["reply_not_rendered"])
    assert r.last_raw == "Save ho gaya." and "no JSON object" in r.last_problem
    assert "Save ho gaya." in caplog.text and "render not used" in caplog.text           # visible in the logs


def test_the_diagnostics_reset_on_success():
    r = Renderer(FakeProvider(text="plain"))
    r.render("Saved.", "x")
    r.provider.text = GOOD
    assert r.render("Saved. Today's profit is ₹350.", "x")[2] == [] and r.last_problem == ""


def test_a_provider_failure_is_named_in_the_diagnostics():
    r = Renderer(FakeProvider(raises=LlmUnavailableError("401")))
    r.render("Saved.", "x")
    assert "the provider failed" in r.last_problem and "401" in r.last_problem


def test_an_invented_number_is_named_in_the_diagnostics():
    r = Renderer(FakeProvider(text='{"language": "hi-IN", "reply": "munafa ₹9,999"}'))
    assert r.render("Today's profit is ₹350.", "x")[2][0].startswith("reply_numbers_invented")
    assert "9999" in r.last_problem


def test_the_rewording_prompt_shows_hinglish_and_does_not_let_the_examples_leak_numbers():
    """Found live: without examples the model labelled our English sentence hi-Latn and changed nothing."""
    sysmsg = brain.SYSTEM_RENDER
    assert "Hinglish means Hindi words written in Roman letters" in sysmsg and "Do NOT leave it in English" in sysmsg
    for example_number in ("1,800", "480", "320"):
        assert example_number in sysmsg                                    # the examples carry numbers...
    assert "never from the examples" in sysmsg                             # ...and the model is told not to use them
    # the example numbers must differ from the ones the smoke test sends, or a copied example would pass the guard
    assert not any(n in sysmsg for n in ("1,400", "₹250", "₹350"))


def test_a_model_that_copies_an_example_number_is_caught_by_the_guard():
    r = Renderer(FakeProvider(text=rendering("hi-Latn", "Save ho gaya. Aaj ka munafa ₹480 hai.")))
    reply, lang, warnings = r.render("Saved. Today's profit is ₹1,150.", "kitna hua")
    assert reply == "Saved. Today's profit is ₹1,150." and warnings[0].startswith("reply_numbers_invented")


def test_a_plain_sentence_in_the_riders_indian_script_is_used():
    """Live eval: "Swiggy నుండి ₹800 ఆదాయం. సరైనదేనా?" came without JSON and the Telugu rider heard English."""
    reply, lang, warnings = Renderer(FakeProvider(text="Swiggy నుండి ₹800 ఆదాయం. సరైనదేనా?")).render(
        "Please confirm: income ₹800 from Swiggy. Is that correct?", "ఈరోజు స్విగ్గీ నుండి 800 రూపాయలు వచ్చాయి")
    assert reply == "Swiggy నుండి ₹800 ఆదాయం. సరైనదేనా?" and lang == "te-IN" and warnings == []


def test_a_hinglish_rider_is_not_answered_in_devanagari():
    """Live eval: a Hinglish follow-up after a Tamil question was answered in Devanagari Hindi."""
    fixed = json.dumps({"language": "hi-Latn", "reply": "16 se 59 saal tak."})
    p = FakeProvider(texts=[json.dumps({"language": "hi-IN", "reply": "16 से 59 साल तक।"}), fixed])
    reply, _, warnings = Renderer(p).render("16 to 59 years.", "isme kitne saal tak register kar sakte hain")
    assert reply == "16 se 59 saal tak." and warnings == []
    assert "reply in Roman letters too" in p.completes[1]["user"]


def test_a_message_with_an_amount_and_no_action_chosen_is_asked_once_more(chat):
    """Live eval: "Swiggy se 600 aaye" came back with no tool call and the rider heard help text."""
    provider = FakeProvider(turns=[[], [("log_entries", {"entries": [
        {"type": "income", "amount": 600, "category": "earnings", "platform": "Swiggy"}]})]])
    out = chat("Swiggy se 600 aaye", understander=Understander(REGISTRY, provider), renderer=None)
    assert out.outcome.intent == "log" and "no_action_chosen" not in out.warnings
    asks = [r for r in provider.requests if r["kind"] == "choose"]
    assert len(asks) == 2 and "called no action" in asks[1]["user"]


def test_a_message_without_an_amount_is_not_asked_again(chat):
    provider = FakeProvider(turns=[[]])
    out = chat("kuch bhi", understander=Understander(REGISTRY, provider), renderer=None)
    assert "no_action_chosen" in out.warnings
    assert len([r for r in provider.requests if r["kind"] == "choose"]) == 1


def test_a_correction_that_names_another_entry_is_not_put_on_the_last_one(chat):
    """Live eval: "yesterday's petrol was actually 300, not 250" with today's Rapido ₹1,000 last was read as
    correct_entry, and the readback offered to make the Rapido income ₹300. It is asked again as change_data."""
    tools.add_transaction(chat.conn, "u", "expense", 250, "fuel", None, "2026-11-24")
    tools.add_transaction(chat.conn, "u", "income", 1000, "earnings", "Rapido", "2026-11-25")
    sql = "UPDATE transactions SET amount = 300 WHERE category = 'fuel' AND amount = 250"
    provider = FakeProvider(turns=[[("correct_entry", {"amount": 300})],
                                   [("change_data", {"request": "petrol 300 not 250", "sql": sql})]])
    out = chat("yesterday's petrol was actually 300, not 250", understander=Understander(REGISTRY, provider),
               renderer=None)
    assert out.outcome.intent == "change" and "Rapido" not in out.outcome.reply
    asks = [r for r in provider.requests if r["kind"] == "choose"]
    assert len(asks) == 2 and "Not correct_entry" in asks[1]["user"]


def test_a_correction_of_the_last_entry_is_kept(chat):
    tools.add_transaction(chat.conn, "u", "expense", 250, "fuel", None, "2026-11-25")
    provider = FakeProvider(turns=[[("correct_entry", {"amount": 300})]])
    out = chat("nahi, 250 nahi 300 tha", understander=Understander(REGISTRY, provider), renderer=None)
    assert out.outcome.intent == "correct" and len([r for r in provider.requests if r["kind"] == "choose"]) == 1


def test_a_one_word_yes_is_answered_in_the_language_of_the_message_before_it(chat):
    """Live eval: an English rider's "yes" was answered in Hinglish."""
    db.log_message(chat.conn, "u", transcript="got 1000 from Rapido today", normalized_text="got 1000 from Rapido today",
                   reply_english="Please confirm", intent="log")
    provider = FakeProvider(turns=[[]], text=rendering("en-IN", "OK."))
    chat("yes", understander=Understander(REGISTRY, provider), renderer=Renderer(provider))
    asked = [r for r in provider.requests if r["kind"] == "complete"][-1]["user"]
    assert "got 1000 from Rapido today" in asked and "plain English" in asked


def test_a_money_question_with_no_action_chosen_is_asked_once_more(chat):
    """Live eval: "kal ka hisaab" came back with no tool call."""
    provider = FakeProvider(turns=[[], [("query_summary", {"period": "yesterday"})]])
    out = chat("kal ka hisaab", understander=Understander(REGISTRY, provider), renderer=None)
    assert len([r for r in provider.requests if r["kind"] == "choose"]) == 2
    assert "no_action_chosen" not in out.warnings


@pytest.mark.parametrize("text, all_time", [
    ("ab tak total kitna incentive mila hai", True), ("aaj tak kitna kamaya", True),
    ("what did I ever spend on fuel", True), ("how much have I earned in total so far", True),
    ("abhi tak ka hisaab", False), ("how much have I earned so far", False),     # often today so far
    ("is hafte ab tak kitna kamaya", False), ("is mahine abhi tak total kharcha", False), ("aaj kitna kamaya", False),
])
def test_all_time_is_told_from_so_far_today(text, all_time):
    assert brain._all_time(text) is all_time


def test_total_till_now_is_asked_for_all_time_not_today(chat):
    """Live eval: "ab tak total kitna incentive mila hai" came as query_summary for today: "no entries today"."""
    tools.add_transaction(chat.conn, "u", "income", 600, "incentive", "Swiggy", "2026-10-02")
    provider = FakeProvider(turns=[[("query_summary", {"kind": "earnings", "period": "today", "category": "incentive"})]])
    out = chat("ab tak total kitna incentive mila hai", understander=Understander(REGISTRY, provider), renderer=None)
    assert "600" in out.outcome.reply


def test_an_off_list_platform_still_gets_the_entry_read_back(chat):
    """Live eval: "yesterday I spent 250 on petrol" came with a platform off the list; the call was refused and
    the rider was told to say yes to an entry that was never proposed."""
    provider = FakeProvider(turns=[[("log_entries", {"entries": [
        {"type": "expense", "amount": 250, "category": "fuel", "platform": "Indian Oil", "date": "2026-11-24"}]})]])
    out = chat("yesterday I spent 250 on petrol", understander=Understander(REGISTRY, provider), renderer=None)
    assert out.outcome.intent == "log" and tools.get_pending(chat.conn, "u", NOW)
    assert out.outcome.entries[0]["platform"] is None


def test_a_query_kept_to_today_when_no_day_was_named_is_asked_again(chat):
    """Live eval: "Indiranagar mein Swiggy se kul kitna kamaya?" was asked with occurred_on = today()."""
    tools.add_transaction(chat.conn, "u", "income", 700, "earnings", "Swiggy", "2026-11-02")
    today_only = "SELECT sum(amount) AS total FROM transactions WHERE platform = 'Swiggy' AND occurred_on = today()"
    every_day = "SELECT sum(amount) AS total FROM transactions WHERE platform = 'Swiggy'"
    provider = FakeProvider(turns=[[("ask_data", {"question": "Swiggy total", "sql": today_only})],
                                   [("ask_data", {"question": "Swiggy total", "sql": every_day})]])
    out = chat("Swiggy se kul kitna kamaya?", understander=Understander(REGISTRY, provider), renderer=None)
    assert "700" in out.outcome.reply
    assert "named no day" in [r for r in provider.requests if r["kind"] == "choose"][1]["user"]


@pytest.mark.parametrize("text", ["aaj Swiggy se kitna kamaya?", "abhi tak kitna hua?", "how much today?",
                                  "இன்று எவ்வளவு?"])
def test_a_query_for_today_is_not_asked_again(text):
    assert not brain._only_today({"sql": "SELECT 1 FROM transactions WHERE occurred_on = today()"}, text)


def test_today_written_as_a_date_is_also_today_only():
    sql = "SELECT sum(amount) FROM transactions WHERE area = 'Indiranagar' AND occurred_on = '2026-11-25'"
    assert brain._only_today({"sql": sql}, "Indiranagar mein Swiggy se kul kitna kamaya?", "2026-11-25")
    assert not brain._only_today({"sql": sql}, "Indiranagar mein Swiggy se kul kitna kamaya?", "2026-11-26")


def test_leaving_out_a_place_and_skipping_a_row_is_asked_again(chat):
    """Live eval: "Koramangala has traffic, the best area after it?" left it out AND took OFFSET 1."""
    tools.add_transaction(chat.conn, "u", "income", 900, "earnings", "Swiggy", "2026-11-02", area="Indiranagar")
    tools.add_transaction(chat.conn, "u", "income", 500, "earnings", "Swiggy", "2026-11-03", area="BTM Layout")
    base = ("SELECT area, sum(amount) AS total FROM transactions WHERE area != 'Koramangala' GROUP BY area "
            "ORDER BY total DESC LIMIT 1")
    provider = FakeProvider(turns=[[("ask_data", {"question": "best after K", "sql": base + " OFFSET 1"})],
                                   [("ask_data", {"question": "best after K", "sql": base})]])
    out = chat("Koramangala mein traffic hai, uske baad best area kaunsa?",
               understander=Understander(REGISTRY, provider), renderer=None)
    assert "Indiranagar" in out.outcome.reply
    assert not brain._skips_twice({"sql": "SELECT area FROM areas ORDER BY 1 LIMIT 1 OFFSET 1"})


def test_an_area_read_from_empty_presence_is_asked_again_from_the_entries(chat):
    """Live eval: "my best day, and which area was I in?" joined presence and said the area was not recorded."""
    tools.add_transaction(chat.conn, "u", "income", 1640, "earnings", "Rapido", "2026-11-22", area="Hitech City")
    from_presence = ("SELECT d.day, p.area FROM days d LEFT JOIN presence p ON p.day = d.day "
                     "ORDER BY d.income DESC LIMIT 1")
    from_entries = ("SELECT occurred_on, area FROM transactions WHERE type = 'income' "
                    "ORDER BY amount DESC LIMIT 1")
    provider = FakeProvider(turns=[[("ask_data", {"question": "best day and area", "sql": from_presence})],
                                   [("ask_data", {"question": "best day and area", "sql": from_entries})]])
    out = chat("mera sabse accha din kaunsa tha aur us din main kis area mein tha?",
               understander=Understander(REGISTRY, provider), renderer=None)
    assert "Hitech City" in out.outcome.reply
    assert "transactions.area" in [r for r in provider.requests if r["kind"] == "choose"][1]["user"]


def test_an_area_from_an_entry_with_no_area_is_asked_again(chat):
    """Live eval: the best day's LIMIT 1 entry was its weekly incentive, which has no area."""
    tools.add_transaction(chat.conn, "u", "income", 1640, "earnings", "Rapido", "2026-11-22", area="Hitech City")
    tools.add_transaction(chat.conn, "u", "income", 450, "incentive", "Rapido", "2026-11-22")
    first = "SELECT occurred_on, area FROM transactions WHERE category = 'incentive' LIMIT 1"
    better = "SELECT occurred_on, area FROM transactions WHERE area IS NOT NULL ORDER BY amount DESC LIMIT 1"
    provider = FakeProvider(turns=[[("ask_data", {"question": "best day and area", "sql": first})],
                                   [("ask_data", {"question": "best day and area", "sql": better})]])
    out = chat("mera sabse accha din aur area?", understander=Understander(REGISTRY, provider), renderer=None)
    assert "Hitech City" in out.outcome.reply
