"""The voice-first page: the microphone leads, typing is tucked away, and hands-free answering is wired to
the questions the backend actually asks.

The page decides to listen for "haan" by matching the reply against two patterns. If a backend sentence is
reworded and stops matching, hands-free answering would silently stop working, so this test runs the page's
own patterns against the real sentences.
"""
import re
from datetime import datetime
from pathlib import Path

from app.core import dates, db, tools
from app.core.actions import REGISTRY
from app.core.registry import Context

PAGE = (Path(__file__).resolve().parent.parent / "app" / "web" / "index.html").read_text(encoding="utf-8")
NOW = datetime(2026, 11, 25, 10, 0, tzinfo=dates.IST)


def page_pattern(name: str) -> re.Pattern:
    m = re.search(rf"const {name} = /(.+?)/;", PAGE)
    assert m, f"{name} not found in the page"
    return re.compile(m.group(1))


CONFIRM, TYPE_Q = page_pattern("CONFIRM"), page_pattern("TYPE_Q")


def run(name, args, conn):
    return REGISTRY.execute(name, args, Context(conn, "u", NOW)).reply


def fresh():
    conn = db.connect(":memory:")
    db.ensure_user(conn, "u")
    return conn


def test_every_question_the_backend_asks_is_recognised_by_the_page():
    conn = fresh()
    asks_confirm = [
        run("log_entries", {"entries": [{"type": "income", "amount": 500}]}, conn),
        run("set_target", {"amount": 1500}, conn),
    ]
    tools.add_transaction(conn, "u", "expense", 100, "fuel", None, NOW.date().isoformat())
    asks_confirm += [run("correct_entry", {"amount": 120}, conn), run("delete_entry", {}, conn)]
    for reply in asks_confirm:
        assert CONFIRM.search(reply), reply
    for entries in ([{"amount": 500}], [{"amount": 500}, {"amount": 200}]):
        reply = run("log_entries", {"entries": entries}, fresh())
        assert TYPE_Q.search(reply), reply


def test_statements_do_not_open_the_microphone():
    conn = fresh()
    tools.add_transaction(conn, "u", "income", 900, "earnings", "Swiggy", NOW.date().isoformat())
    for reply in (run("query_summary", {"kind": "summary"}, conn), run("help", {}, conn),
                  run("get_target_progress", {}, conn)):
        assert not CONFIRM.search(reply) and not TYPE_Q.search(reply), reply


def test_the_microphone_is_the_main_control_and_typing_is_tucked_away():
    assert 'id="mic"' in PAGE and 'aria-label="Tap and speak"' in PAGE
    assert re.search(r'<details class="typebox"[^>]*>\s*<summary>Type or upload instead</summary>', PAGE)
    assert PAGE.index('id="mic"') < PAGE.index('id="text"')


def test_hands_free_is_on_by_default_and_can_be_turned_off():
    assert '<input id="handsfree" type="checkbox" checked>' in PAGE
    assert 'store.set("munshi-handsfree"' in PAGE


def test_listening_ends_by_itself_and_never_exceeds_what_the_backend_accepts():
    limits = dict(re.findall(r"(SILENCE_MS|FIRST_WAIT_MS|ANSWER_WAIT_MS|MAX_MS) = (\d+)", PAGE))
    assert int(limits["SILENCE_MS"]) <= 2000            # stops soon after the rider stops talking
    assert int(limits["ANSWER_WAIT_MS"]) <= 8000        # an unanswered question does not keep the mic open
    assert int(limits["MAX_MS"]) < 60000                # the backend refuses notes over 60 seconds


def test_only_spoken_messages_lead_to_hands_free_listening():
    assert "const listenAfter = asks && spoken && handsfree.checked;" in PAGE
    assert "post(f, null, false, false)" in PAGE          # typed text: not spoken, not audio
    assert "post(f, rb, spoken, true)" in PAGE            # a voice note
    assert 'sendAudio(file.files[0], file.files[0].name, false)' in PAGE   # an uploaded file: audio, not live


def test_the_reply_time_is_shown():
    assert '"replied in " + seconds.toFixed(1) + " s"' in PAGE


def test_text_comes_first_and_the_voice_after():
    assert 'form.append("voice", "never")' in PAGE            # /process answers with text only
    assert 'fetch("/voice"' in PAGE and "fetchVoice(b, r.message_id, listenAfter)" in PAGE
    assert 'const wantVoice = voice.value === "always" || (voice.value === "auto" && hadAudio);' in PAGE


def test_moving_on_drops_a_voice_still_being_made():
    assert "voiceTicket++;" in PAGE and "if (ticket !== voiceTicket) return;" in PAGE
