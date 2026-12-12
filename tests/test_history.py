"""The conversation the model reads each message in: every kind of exchange (money, questions, small talk) from
the last half hour, so a follow-up survives an unrelated message in between; nothing older."""
import json
from datetime import UTC, datetime, timedelta

from app.core import brain, dates, db
from app.core.actions import REGISTRY
from app.core.brain import Understander
from app.core.registry import Context
from tests.fakes import FakeProvider

NOW = datetime.now(dates.IST)


def book():
    conn = db.connect(":memory:")
    db.ensure_user(conn, "u")
    return conn


def log(conn, text, intent, reply="ok", actions=None):
    db.log_message(conn, "u", normalized_text=text, reply_english=reply, reply_user_language=reply, intent=intent,
                   actions_json=json.dumps(actions) if actions else None)


def context(conn):
    turns = db.recent_turns(conn, "u", brain.HISTORY_TURNS, brain.HISTORY_MINUTES)
    return brain.build_context(Context(conn, "u", NOW), None, turns, None)


def test_every_kind_of_exchange_is_kept_with_what_it_was():
    conn = book()
    log(conn, "Indiranagar mein Swiggy se kul kitna kamaya", "ask_data", "From your records: 5,310.",
        [{"name": "ask_data", "args": {"question": "Swiggy in Indiranagar",
                                       "sql": "SELECT sum(amount) FROM transactions WHERE platform = 'Swiggy'"}}])
    log(conn, "kal match kaun jeeta", "help", "I only know your money and a few schemes.")
    text = context(conn)
    assert "rider: Indiranagar mein Swiggy se kul kitna kamaya" in text
    assert "assistant (ask_data): From your records: 5,310." in text
    assert "ask_data query: SELECT sum(amount) FROM transactions WHERE platform = 'Swiggy'" in text
    assert "rider: kal match kaun jeeta" in text and "assistant (help)" in text      # the off-topic turn too
    assert "even with an unrelated exchange in between" in text
    assert "(0 min ago)" in text


def test_only_the_last_six_and_only_the_last_half_hour():
    conn = book()
    for i in range(8):
        log(conn, f"message {i}", "help")
    text = context(conn)
    assert "message 1" not in text and "message 2" in text and "message 7" in text
    old = (datetime.now(UTC) - timedelta(minutes=45)).strftime("%Y-%m-%d %H:%M:%S")
    conn.execute("UPDATE messages SET created_at = ?", (old,))
    assert "message 7" not in context(conn) and "conversation so far" not in context(conn)


def test_the_model_is_given_the_history_with_the_new_message():
    conn = book()
    log(conn, "e-Shram kya hai", "help", "e-Shram is the national register.")
    provider = FakeProvider([[("help", {})]])
    brain.handle(conn, "u", "uske liye kya chahiye", now=NOW, understander=Understander(REGISTRY, provider),
                 renderer=None)
    user = provider.chooses[0]["user"]
    assert "rider: e-Shram kya hai" in user and user.endswith("The rider says: uske liye kya chahiye")
