"""The developer scripts: scripts/converse.py (scripted and --chat), scripts/debug_message.py and scripts/e2e_http.py.

The scripts run against the real model from a developer's machine; here a well-behaved stand-in model plays
the same conversations, which proves the scripts work and that every expectation in the conversation file is
achievable (a wrong expectation would fail every live run)."""
import importlib.util
import json
from pathlib import Path

import pytest

from app.core import brain
from app.core.actions import REGISTRY
from app.llm.base import ToolCall

ROOT = Path(__file__).resolve().parent.parent

INCOME, EXPENSE = "income", "expense"
SCRIPT = {
    "aaj Swiggy se 1400 aaye aur petrol 250 ka dala": [("log_entries", {"entries": [
        {"type": INCOME, "amount": 1400, "platform": "Swiggy"}, {"type": EXPENSE, "amount": 250, "category": "fuel"}]})],
    "Zomato se 900 mile": [("log_entries", {"entries": [{"type": INCOME, "amount": 900, "platform": "Zomato"}]})],
    "aaj 500": [("log_entries", {"entries": [{"amount": 500}]})],
    "income tha": [("log_entries", {"entries": [{"type": INCOME, "amount": 500}]})],
    "petrol 250": [("log_entries", {"entries": [{"type": EXPENSE, "amount": 250, "category": "fuel"}]})],
    "250 nahi 300 tha": [("correct_entry", {"amount": 300})],
    "aaj Swiggy se 1400 aaye": [("log_entries", {"entries": [{"type": INCOME, "amount": 1400, "platform": "Swiggy"}]})],
    "target 1500 rakho": [("set_target", {"amount": 1500})],
    "Swiggy se 600 aaye": [("log_entries", {"entries": [{"type": INCOME, "amount": 600, "platform": "Swiggy"}]})],
    "target kitna bacha": [("get_target_progress", {})],
    "kal ka hisaab": [("query_summary", {"kind": "summary", "period": "yesterday"})],
    "is hafte kitna kamaya": [("query_summary", {"kind": "earnings", "period": "this_week"})],
    "kaunsa din sabse accha jaata hai": [("analyze", {"group_by": "weekday"})],
    "paisa kahan jaata hai": [("analyze", {"group_by": "category"})],
    "kya karun": [("suggest", {})],
    "petrol kaise kam karun": [("suggest", {"topic": "costs"})],
    "आज स्विगी से 800 रुपये मिले": [("log_entries", {"entries": [{"type": INCOME, "amount": 800, "platform": "Swiggy"}]})],
    "Got 1200 from Uber": [("log_entries", {"entries": [{"type": INCOME, "amount": 1200, "platform": "Uber"}]})],
    "Got 1200 from Uber and spent 80 on tea": [("log_entries", {"entries": [
        {"type": INCOME, "amount": 1200, "platform": "Uber"}, {"type": EXPENSE, "amount": 80, "category": "food"}]})],
}


class ScriptedModel:
    """Chooses the action a good model would for each scripted message; rewords by echoing our English in the
    rider's script; declines free-form steps (insight, explanation, suggestion, conversation), so the fixed,
    computed sentence is what the checks see."""
    name, model = "scripted", "scripted"

    def choose_actions(self, system, tools, user, max_tokens=None):
        said = user.split("The rider says: ", 1)[1].strip()
        for text, calls in SCRIPT.items():
            if brain.preprocess(text) == said:
                return [ToolCall(n, a) for n, a in calls]
        return [ToolCall("help", {})]

    def complete(self, system, user, max_tokens=None):
        if "The assistant's English reply:" not in user:
            return ""
        rider = user.split("The rider wrote: ", 1)[1].split("\n\nThe assistant's English reply:")[0]
        english = user.split("The assistant's English reply:", 1)[1].split("\n\n")[0].strip()
        if brain.script.indian_script(rider):       # a good model writes in the rider's script
            english = f"ठीक है। {english}"
        return json.dumps({"language": brain.guess_language(rider), "reply": english})


@pytest.fixture
def model(monkeypatch):
    m = ScriptedModel()
    monkeypatch.setattr(brain, "get_understander", lambda: brain.Understander(REGISTRY, m))
    monkeypatch.setattr(brain, "get_renderer", lambda: brain.Renderer(m))
    return m


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ================================================================== converse.py
def test_every_conversation_in_the_file_passes_with_a_well_behaved_model(model):
    converse = load("converse")
    lines = []
    assert converse.main([], out=lines.append) == 0, "\n".join(lines)
    convs = json.loads((ROOT / "tests" / "conversations" / "core.json").read_text(encoding="utf-8"))["conversations"]
    assert f"{len(convs)}/{len(convs)} conversation runs passed" in lines[-1]


def test_a_wrong_answer_is_reported_with_its_reason(model, monkeypatch):
    converse = load("converse")
    SCRIPT_BAD = dict(SCRIPT, **{"aaj Swiggy se 1400 aaye aur petrol 250 ka dala": [("help", {})]})
    monkeypatch.setattr(model, "choose_actions", lambda s, t, u, max_tokens=None: [
        ToolCall(n, a) for n, a in next((c for k, c in SCRIPT_BAD.items() if brain.preprocess(k) ==
                                          u.split("The rider says: ", 1)[1].strip()), [("help", {})])])
    lines = []
    assert converse.main(["--only", "log two entries"], out=lines.append) == 1
    text = "\n".join(lines)
    assert "FAIL intent: help, expected log" in text and "FAIL awaiting: None, expected confirm" in text
    assert "FAIL  log two entries, confirm, save" in text


def test_repeat_and_json_report(model, tmp_path):
    converse = load("converse")
    lines = []
    report = tmp_path / "r.json"
    assert converse.main(["--only", "say no", "--repeat", "3", "--json", str(report)], out=lines.append) == 0
    assert "(3/3 runs passed)" in "\n".join(lines)
    data = json.loads(report.read_text())
    assert len(data["results"]) == 3 and data["results"][0]["turns"][1]["intent"] == "reject"


def test_each_conversation_starts_with_a_fresh_book(model):
    converse = load("converse")
    conv = {"name": "x", "turns": [{"say": "petrol 250"}, {"say": "haan", "expect": {"saved_count": 1}}]}
    assert converse.run_conversation(conv, out=lambda *_: None)["failed_checks"] == 0
    assert converse.run_conversation(conv, out=lambda *_: None)["failed_checks"] == 0     # not 2: a new book


def test_a_crash_is_a_failed_turn_not_a_dead_script(model, monkeypatch):
    converse = load("converse")
    from app import pipeline
    monkeypatch.setattr(pipeline, "process", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    lines = []
    r = converse.run_conversation({"name": "x", "turns": [{"say": "hi"}]}, out=lines.append)
    assert r["failed_checks"] == 1 and "CRASH RuntimeError: boom" in "\n".join(lines)


def test_chat_mode_keeps_one_book_across_messages_and_runs(model, tmp_path):
    converse = load("converse")
    said = iter(["aaj Swiggy se 1400 aaye", "haan", "/quit"])
    lines = []
    path = tmp_path / "chat.db"
    assert converse.chat(verbose=True, db_path=path, read=lambda _: next(said), out=lines.append) == 0
    text = "\n".join(lines)
    assert "1,400" in text and "normalised:" in text and "ERROR" not in text
    from app.core import db
    assert db.connect(str(path)).execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 1
    def end_of_input(_):
        raise EOFError
    assert converse.chat(fresh=True, db_path=path, read=end_of_input, out=lines.append) == 0   # starts empty
    assert db.connect(str(path)).execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 0


# ================================================================== debug_message.py
class TalkingModel(ScriptedModel):
    """Answers the first message in words instead of choosing an action - what Sarvam did in a live check."""
    last_finish, last_usage = "stop", {"completion_tokens": 42}

    def __init__(self):
        self.last_response = {}

    def choose_actions(self, system, tools, user, max_tokens=None):
        if "1400" in user.split("The rider says: ", 1)[1]:          # this message, not the earlier turns
            self.last_response = {"choices": [{"message": {"content": "Swiggy se ₹1,400 aaye, sahi hai?"}}]}
            return []
        return super().choose_actions(system, tools, user, max_tokens)


def test_the_tracer_shows_each_stage_and_why_nothing_happened(monkeypatch):
    debug = load("debug_message")
    model = TalkingModel()
    monkeypatch.setattr(debug, "get_provider", lambda: model)
    lines = []
    assert debug.main(["aaj Swiggy se 1400 aaye", "petrol 250", "haan"], out=lines.append) == 0
    text = "\n".join(lines)
    assert "model call 1 : understand (choose an action)" in text and "finish=stop" in text
    assert "no action  : the model answered with text instead: 'Swiggy se ₹1,400 aaye, sahi hai?'" in text
    assert "model call 2 : reword in the rider's language" in text
    assert "action       : log   awaiting confirm" in text
    assert "rider hears  : Saved. Today's profit is -₹250." in text or "rider hears  : Saved." in text


def test_the_tracer_shows_our_checks_refusing_an_invented_number(monkeypatch):
    debug = load("debug_message")
    model = ScriptedModel()
    monkeypatch.setattr(model, "choose_actions", lambda s, t, u, max_tokens=None: [
        ToolCall("log_entries", {"entries": [{"type": "income", "amount": 9999}]})])
    monkeypatch.setattr(debug, "get_provider", lambda: model)
    lines = []
    debug.main(["Swiggy ka paisa aaya"], out=lines.append)
    text = "\n".join(lines)
    assert "our checks" in text and "numbers the rider did not say: ['9999']" in text


def test_the_tracer_with_sample_data_and_full_prompts(monkeypatch):
    debug = load("debug_message")
    monkeypatch.setattr(debug, "get_provider", lambda: ScriptedModel())
    lines = []
    debug.main(["kaunsa din sabse accha jaata hai", "--sample-data", "--show-prompts"], out=lines.append)
    text = "\n".join(lines)
    assert "sample data:" in text and "entries added" in text and "system     : You route messages" in text
    assert "action       : analyze" in text


def test_the_tracer_without_a_model_says_so(monkeypatch):
    debug = load("debug_message")
    monkeypatch.setattr(debug, "get_provider", lambda: None)
    lines = []
    debug.main(["hello"], out=lines.append)
    assert lines[0] == "model: none (BRAIN is not set)"


# ================================================================== e2e_http.py
def test_the_http_run_passes_against_a_working_server(model, monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import create_app
    monkeypatch.setenv("DEMO_DATA", "new_users")
    monkeypatch.setattr("app.status.model_status", lambda: {"provider": "scripted", "ready": True, "message": "ok"})
    e2e = load("e2e_http")
    lines = []
    code = e2e.main([], client=TestClient(create_app(":memory:")), out=lines.append)
    text = "\n".join(lines)
    assert code == 0, text
    for name in ("health", "status", "sample data", "log two entries", "voice of that reply", "repeat in the middle",
                 "say haan", "a summary", "a suggestion", "free conversation", "Hindi in Devanagari",
                 "its voice, as MP3", "English", "say nahi"):
        assert any(l.startswith("PASS") and name in l for l in lines), (name, text)
    assert "skip  a voice note" in text


def test_the_http_run_stops_when_the_server_has_no_model():
    from fastapi.testclient import TestClient
    from app.main import create_app
    e2e = load("e2e_http")
    lines = []
    assert e2e.main([], client=TestClient(create_app(":memory:")), out=lines.append) == 1
    assert "model=NOT ready" in "\n".join(lines) and "stopping here" in "\n".join(lines)


def test_the_http_run_sends_a_voice_note(model, monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    from app.main import create_app
    from tests.audio_helpers import make_audio
    monkeypatch.setattr("app.status.model_status", lambda: {"provider": "scripted", "ready": True, "message": "ok"})
    note = tmp_path / "note.wav"
    note.write_bytes(make_audio("wav"))
    lines = []
    load("e2e_http").main(["--audio", str(note)], client=TestClient(create_app(":memory:")), out=lines.append)
    assert any(l.startswith("PASS") and "a voice note" in l and "heard" in l for l in lines), "\n".join(lines)


def test_the_tracer_leaves_the_app_as_it_found_it(monkeypatch):
    """Regression: it replaced the model functions for good, so tests that ran after it used its stand-in."""
    import logging
    debug = load("debug_message")
    before = (brain.get_understander, brain.get_renderer, logging.getLogger("munshi").propagate)
    monkeypatch.setattr(debug, "get_provider", lambda: ScriptedModel())
    debug.main(["hello"], out=lambda *_: None)
    assert (brain.get_understander, brain.get_renderer, logging.getLogger("munshi").propagate) == before
