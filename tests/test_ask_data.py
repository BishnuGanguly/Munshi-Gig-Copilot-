"""`ask_data`: questions no fixed action answers, where the model writes the SELECT itself.

What must hold, whatever query the model writes:
  - it sees only this rider's rows, and can change nothing, reach no file, and not run forever;
  - a figure the rider hears comes from the rows (the number guard), not from the model;
  - a figure written INTO the query must be one the rider said (dates and small numbers are structure);
  - a query that fails gives an honest "couldn't work that out", never a guess.
The model's own SQL is judged live against real data by scripts/eval_ask_data.py.
"""
import json
from datetime import date, datetime

import pytest

from app.core import brain, data_query, dates, db, demo_data, tools
from app.core.actions import COULD_NOT_WORK_OUT, REGISTRY
from app.core.brain import Renderer, Understander, ungrounded_numbers
from app.core.registry import Context
from tests.fakes import FakeProvider

TODAY = date(2026, 11, 25)
NOW = datetime(2026, 11, 25, 20, 0, tzinfo=dates.IST)


@pytest.fixture
def conn():
    c = db.connect(":memory:")
    for u in ("u", "other"):
        db.ensure_user(c, u)
    tools.add_transaction(c, "u", "income", 1400, "earnings", "Swiggy", "2026-11-15", area="Koramangala", shift="Dinner")
    tools.add_transaction(c, "u", "expense", 250.5, "fuel", None, "2026-11-15")
    tools.add_transaction(c, "u", "income", 900, "earnings", "Zomato", "2026-11-20")
    tools.add_transaction(c, "u", "expense", 1200, "repair", None, "2026-11-20")
    tools.add_transaction(c, "u", "saving", 200, "savings", None, "2026-11-20")
    tools.set_target(c, "u", 1500, TODAY)
    tools.add_transaction(c, "other", "income", 99999, "earnings", "Uber", "2026-11-15")
    return c


def ctx(conn):
    return Context(conn, "u", NOW)


def rows(conn, sql):
    return data_query.run(ctx(conn), sql)[1]


# ---------------------------------------------------------------- the sandbox
def test_only_this_riders_rows_are_there(conn):
    assert rows(conn, "SELECT sum(amount) AS total FROM transactions WHERE type = 'income'") == [{"total": 2300}]
    assert rows(conn, "SELECT count(*) AS n FROM transactions") == [{"n": 5}]
    assert rows(conn, "SELECT max(amount) AS biggest FROM transactions") == [{"biggest": 1400}]
    assert rows(conn, "SELECT amount, effective_from FROM targets") == [{"amount": 1500, "effective_from": "2026-11-25"}]


def test_values_come_back_as_plain_numbers_and_iso_dates_on_either_database(conn):
    (r,) = rows(conn, "SELECT amount, occurred_on, created_at, area, shift FROM transactions WHERE type = 'expense' "
                      "AND category = 'fuel'")
    assert r["amount"] == 250.5 and r["occurred_on"] == "2026-11-15" and r["area"] is None
    assert len(r["created_at"]) == 19 and r["created_at"][4] == "-"
    (r,) = rows(conn, "SELECT area, shift FROM transactions WHERE platform = 'Swiggy'")
    assert r == {"area": "Koramangala", "shift": "Dinner"}


def test_today_is_the_riders_today_not_the_servers(conn):
    assert rows(conn, "SELECT today() AS d, date(today(), '-10 days') AS ten_ago") == [
        {"d": "2026-11-25", "ten_ago": "2026-11-15"}]


def test_floats_are_rounded_to_paise(conn):
    assert rows(conn, "SELECT 1.0 * sum(amount) / 3 AS third FROM transactions WHERE type = 'income'") == [
        {"third": 766.67}]


@pytest.mark.parametrize("sql", [
    "DELETE FROM transactions",
    "UPDATE transactions SET amount = 1",
    "INSERT INTO transactions (amount) VALUES (1)",
    "DROP TABLE transactions",
    "SELECT 1; DELETE FROM transactions",
    "SELECT 1; SELECT 2",
    "ATTACH DATABASE 'munshi.db' AS x",
    "PRAGMA table_info(transactions)",
    "WITH x AS (SELECT 1) DELETE FROM transactions",
    "SELECT load_extension('evil')",
    "SELECT * FROM users",
    "SELECT * FROM messages",
    "",
    "   ;  ",
    "SELECT 1 " + "+ 1 " * 1000,
])
def test_anything_but_one_read_of_the_riders_tables_is_refused(conn, sql):
    with pytest.raises(data_query.QueryError):
        data_query.run(ctx(conn), sql)
    assert conn.execute("SELECT count(*) FROM transactions").fetchone()[0] == 6    # nothing changed


def test_a_query_that_never_ends_is_stopped(conn):
    with pytest.raises(data_query.QueryError, match="interrupted"):
        data_query.run(ctx(conn), "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n) "
                                  "SELECT count(*) FROM n")


def test_a_recursive_query_that_ends_is_fine(conn):
    days = rows(conn, "WITH RECURSIVE d(day) AS (SELECT '2026-11-14' UNION ALL SELECT date(day, '+1 day') FROM d "
                      "WHERE day < '2026-11-21') SELECT count(*) AS days_off FROM d WHERE day NOT IN "
                      "(SELECT occurred_on FROM transactions WHERE type = 'income')")
    assert days == [{"days_off": 6}]


def test_many_rows_are_cut_and_flagged(conn):
    for i in range(40):
        tools.add_transaction(conn, "u", "expense", 10 + i, "food", None, "2026-11-21")
    cols, got, more = data_query.run(ctx(conn), "SELECT amount FROM transactions ORDER BY id")
    assert cols == ["amount"] and len(got) == data_query.MAX_ROWS and more


def test_the_plain_answer_reads_the_rows():
    assert data_query.plain_answer([], False) == "I found nothing in your records for that."
    assert data_query.plain_answer([{"total": None}], False) == "I found nothing in your records for that."
    assert data_query.plain_answer([{"total": 1400}], False) == "From your records: 1,400."
    assert data_query.plain_answer([{"day": "2026-11-15", "total_income": 1400}], False) == (
        "From your records: day: 2026-11-15; total income: 1,400.")
    many = [{"amount": i} for i in range(8)]
    assert data_query.plain_answer(many, False).endswith("and more.")


def test_the_schema_the_model_is_given_names_every_column_and_value():
    for word in ("transactions(", "targets(", "occurred_on", "'saving'", "'fuel'", "'Swiggy'", "'Dinner'",
                 "today()", "negative"):
        assert word in data_query.SCHEMA
    spec = next(d for d in REGISTRY.tool_definitions() if d["name"] == "ask_data")
    assert data_query.SCHEMA in spec["description"] and spec["input_schema"]["required"] == ["question", "sql"]


# ---------------------------------------------------------------- questions a rider asks, against ground truth
def _book(conn):
    db.ensure_user(conn, "r")
    demo_data.seed(conn, "r", TODAY)
    return Context(conn, "r", NOW), [dict(r) for r in conn.execute(
        "SELECT type, amount, category, platform, occurred_on FROM transactions WHERE user_id = 'r'")]


def test_questions_no_fixed_action_answers_are_answered_from_a_real_book(conn):
    c, book = _book(conn)
    run = lambda sql: data_query.run(c, sql)[1]
    income = [e for e in book if e["type"] == "income"]
    day = sorted({str(e["occurred_on"]) for e in income})[-5]

    # "15 tareekh ko kitna kamaya" (a particular date)
    want = sum(float(e["amount"]) for e in income if str(e["occurred_on"]) == day)
    assert run(f"SELECT sum(amount) AS income FROM transactions WHERE type = 'income' AND occurred_on = '{day}'"
               ) == [{"income": pytest.approx(want)}]
    # "is mahine kitne din kaam kiya" (counting days)
    month = TODAY.isoformat()[:7]
    want = len({str(e["occurred_on"]) for e in income if str(e["occurred_on"]).startswith(month)})
    assert run("SELECT count(DISTINCT occurred_on) AS days_worked FROM transactions WHERE type = 'income' AND "
               "strftime('%Y-%m', occurred_on) = strftime('%Y-%m', today())") == [{"days_worked": want}]
    # "sabse bada kharcha" (the biggest single entry)
    want = max(float(e["amount"]) for e in book if e["type"] == "expense")
    assert run("SELECT max(amount) AS biggest_expense FROM transactions WHERE type = 'expense'"
               ) == [{"biggest_expense": pytest.approx(want)}]
    # "kitne din 1000 se zyada kamaya" (days above an amount)
    per_day: dict = {}
    for e in income:
        per_day[str(e["occurred_on"])] = per_day.get(str(e["occurred_on"]), 0) + float(e["amount"])
    want = sum(1 for v in per_day.values() if v > 1000)
    assert run("SELECT count(*) AS days FROM (SELECT occurred_on, sum(amount) AS s FROM transactions WHERE "
               "type = 'income' GROUP BY occurred_on) WHERE s > 1000") == [{"days": want}]


# ---------------------------------------------------------------- the number guard on the query
@pytest.mark.parametrize("sql,said,ok", [
    ("SELECT count(*) FROM (SELECT occurred_on, sum(amount) s FROM transactions GROUP BY 1) WHERE s > 1000",
     "kitne din 1000 se zyada kamaya", True),
    ("SELECT sum(amount) FROM transactions WHERE occurred_on = '2026-11-15'", "15 tareekh ko kitna kamaya", True),
    ("SELECT sum(amount) FROM transactions WHERE occurred_on >= date(today(), '-365 days')", "is saal", True),
    ("SELECT amount FROM transactions ORDER BY id DESC LIMIT 5", "last entries", True),
    ("SELECT round(avg(amount), 2) FROM transactions WHERE created_at >= '2026-11-01 18:30:00'", "average", True),
    ("SELECT 5000 AS income", "aaj kitna kamaya", False),
    ("SELECT sum(amount) + 2500 AS income FROM transactions", "kitna kamaya", False),
    ("SELECT count(*) FROM transactions WHERE amount > 1500", "kitne din 1000 se zyada", False),
])
def test_a_figure_in_the_query_must_be_one_the_rider_said(sql, said, ok):
    assert (ungrounded_numbers({"question": "q 99999", "sql": sql}, said) == []) == ok


# ---------------------------------------------------------------- through the brain
def _say(conn, text, sql, render_text=None, renderer=True):
    u = Understander(REGISTRY, FakeProvider([[("ask_data", {"question": "q", "sql": sql})]]))
    provider = FakeProvider(text=render_text or "")
    r = Renderer(provider) if renderer else None
    return brain.handle(conn, "u", text, now=NOW, understander=u, renderer=r), provider


def test_a_data_question_is_answered_from_the_rows(conn):
    res, provider = _say(conn, "15 tareekh ko kitna kamaya",
                         "SELECT sum(amount) AS income FROM transactions WHERE type = 'income' "
                         "AND occurred_on = '2026-11-15'",
                         json.dumps({"language": "hi-Latn", "reply": "15 November ko aapne ₹1,400 kamaye.",
                                     "used": ["income"]}))
    assert res.outcome.intent == "ask_data" and res.reply_user == "15 November ko aapne ₹1,400 kamaye."
    assert res.outcome.facts["rows"] == [{"income": 1400}]
    (call,) = provider.completes
    assert call["system"] == brain.SYSTEM_DATA and '"income": 1400' in call["user"]
    assert res.outcome.actions[0]["args"]["sql"].startswith("SELECT sum(amount)")      # the query is audited


def test_a_figure_the_rows_do_not_hold_is_refused_and_the_rows_are_said_instead(conn):
    res, _ = _say(conn, "15 tareekh ko kitna kamaya",
                  "SELECT sum(amount) AS income FROM transactions WHERE type = 'income' AND occurred_on = '2026-11-15'",
                  json.dumps({"language": "en-IN", "reply": "You earned ₹1,650 on 15 November."}))
    assert "1,650" not in res.reply_user and any(w.startswith("insight_not_used") for w in res.warnings)
    assert res.outcome.reply == "From your records: 1,400."


def test_a_loss_found_by_a_query_is_handed_over_as_a_loss_never_as_a_minus(conn):
    sql = ("SELECT sum(CASE WHEN type = 'income' THEN amount ELSE 0 END) - "
           "sum(CASE WHEN type = 'expense' THEN amount ELSE 0 END) AS profit FROM transactions "
           "WHERE occurred_on = '2026-11-20'")
    res, provider = _say(conn, "20 tareekh ko profit kitna tha", sql,
                         json.dumps({"language": "en-IN", "reply": "On 20 November you spent ₹300 more than you "
                                                                   "earned: a loss."}))
    assert res.outcome.facts["rows"] == [{"profit": "a loss of 300"}]
    assert res.reply_user == "On 20 November you spent ₹300 more than you earned: a loss."
    assert "-300" not in provider.completes[0]["user"]
    res, _ = _say(conn, "20 tareekh ko profit kitna tha", sql,
                  json.dumps({"language": "en-IN", "reply": "Your profit on 20 November was ₹-300."}))
    assert any(w.startswith("insight_not_used") for w in res.warnings)       # a minus the facts never had
    res, _ = _say(conn, "20 tareekh ko profit kitna tha", sql, renderer=False)
    assert res.reply_user == "From your records: a loss of 300."


def test_without_a_model_to_word_it_the_rows_are_read_out(conn):
    res, _ = _say(conn, "how many entries", "SELECT count(*) AS entries FROM transactions", renderer=False)
    assert res.reply_user == "From your records: 5."


def test_a_query_that_fails_says_so_and_guesses_nothing(conn):
    res, _ = _say(conn, "kitna kamaya", "SELECT sum(amont) FROM transactions", renderer=False)
    assert res.reply_user == COULD_NOT_WORK_OUT and any(w.startswith("query_failed") for w in res.warnings)
    res, _ = _say(conn, "sab delete karo", "DELETE FROM transactions", renderer=False)
    assert res.reply_user == COULD_NOT_WORK_OUT
    assert conn.execute("SELECT count(*) FROM transactions WHERE user_id = 'u'").fetchone()[0] == 5


def test_a_query_with_an_invented_figure_is_never_run(conn):
    res, _ = _say(conn, "aaj kitna kamaya", "SELECT 5000 AS income", renderer=False)
    assert res.outcome.intent == "help" and "no_usable_action" in res.warnings
    assert "5000" not in res.reply_user and "5,000" not in res.reply_user


def test_the_router_is_told_when_to_write_a_query():
    assert "`ask_data`" in brain.SYSTEM_UNDERSTAND and "15 tareekh" in brain.SYSTEM_UNDERSTAND
    guide = json.dumps(REGISTRY.guide())
    assert "how many days they worked" in guide          # the rider can be told it exists
