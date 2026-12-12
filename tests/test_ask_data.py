"""`ask_data`: questions no fixed action answers, where the model writes the SELECT itself.

What must hold, whatever query the model writes:
  - it sees only this rider's rows, and can change nothing, reach no file, and not run forever;
  - a figure the rider hears comes from the rows (the number guard), not from the model;
  - a figure written INTO the query must be one the rider said (dates and small numbers are structure);
  - a query that fails gives an honest "couldn't work that out", never a guess.
The model's own SQL is judged live against real data by scripts/eval_ask_data.py.
"""
import json
from datetime import date, datetime, timedelta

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


def test_this_month_starts_at_month_start(conn):
    """Live eval: the model wrote date(strftime('%Y-%m', today()), '+1 month'), which is NULL, and a rider who
    worked 9 days heard 0. month_start() gives the date ready-made."""
    assert rows(conn, "SELECT month_start() AS m") == [{"m": "2026-11-01"}]
    assert "month_start()" in data_query.SCHEMA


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


# ---------------------------------------------------------------- places, days, and where the rider is
from app.core import presence

KORAMANGALA = {"lat": 12.9352, "lon": 77.6245, "accuracy_m": 30}


def _ravi(conn):
    """Ravi's sample book (Bengaluru: Koramangala pays best, then Indiranagar, BTM Layout)."""
    db.ensure_user(conn, "r")
    demo_data.seed(conn, "r", TODAY, demo_data.PERSONAS[0])
    return Context(conn, "r", NOW)


def test_where_the_rider_is_now_and_how_far_their_areas_are(conn):
    c = _ravi(conn)
    q = ("SELECT t.area, round(sum(amount) / count(DISTINCT occurred_on)) AS per_day, "
         "km(here_lat(), here_lon(), a.lat, a.lon) AS km FROM transactions t "
         "JOIN areas a ON a.area = t.area AND a.city = home_city() WHERE type = 'income' GROUP BY t.area "
         "ORDER BY per_day DESC")
    before = data_query.run(c, q)[1]
    assert [r["km"] for r in before] == [None, None, None]          # no location shared: no distance, not a guess
    assert data_query.run(c, "SELECT home_city() AS c, here_area() AS a")[1] == [{"c": "Bengaluru", "a": None}]

    presence.record(conn, "r", NOW, "message", KORAMANGALA)
    rows = data_query.run(c, q)[1]
    assert {r["area"] for r in rows} == {"Koramangala", "Indiranagar", "BTM Layout"}
    by = {r["area"]: r["km"] for r in rows}
    assert by["Koramangala"] <= 0.2 and 3 < by["Indiranagar"] < 5 and 2 < by["BTM Layout"] < 3
    assert data_query.run(c, "SELECT here_area() AS a, here_city() AS c")[1] == [{"a": "Koramangala", "c": "Bengaluru"}]
    second = data_query.run(c, "SELECT area FROM transactions WHERE type = 'income' AND area IS NOT NULL "
                               "GROUP BY area ORDER BY sum(amount) * 1.0 / count(DISTINCT occurred_on) DESC "
                               "LIMIT 1 OFFSET 1")[1]
    assert second[0]["area"] in ("Indiranagar", "BTM Layout")


def test_a_location_from_long_ago_is_not_where_the_rider_is(conn):
    c = _ravi(conn)
    presence.record(conn, "r", NOW - timedelta(hours=3), "message", KORAMANGALA)
    assert data_query.run(c, "SELECT here_lat() AS lat, home_city() AS city")[1] == [{"lat": None, "city": "Bengaluru"}]
    (row,) = data_query.run(c, "SELECT area, shift, day FROM presence")[1]
    assert row == {"area": "Koramangala", "shift": "Afternoon", "day": "2026-11-25"}


def test_another_riders_locations_are_not_there(conn):
    presence.record(conn, "other", NOW, "message", KORAMANGALA)
    assert rows(conn, "SELECT count(*) AS n FROM presence") == [{"n": 0}]
    assert rows(conn, "SELECT here_area() AS a") == [{"a": None}]


def test_the_days_view_has_totals_and_the_target_in_force(conn):
    tools.set_target(conn, "u", 1000, date(2026, 11, 1))           # in force on the 15th and 20th
    got = rows(conn, "SELECT day, weekday, income, expense, saving, profit, target, target_met FROM days ORDER BY day")
    assert got == [
        {"day": "2026-11-15", "weekday": "Sunday", "income": 1400, "expense": 250.5, "saving": 0, "profit": 1149.5,
         "target": 1000, "target_met": 1},
        {"day": "2026-11-20", "weekday": "Friday", "income": 900, "expense": 1200, "saving": 200,
         "profit": "a loss of 300", "target": 1000, "target_met": 0}]


def test_the_areas_table_knows_every_named_area():
    from app.core import places
    box = data_query.sandbox(Context(db.connect(":memory:"), "nobody", NOW))
    n = box.execute("SELECT count(*) FROM areas").fetchone()[0]
    assert n == sum(len(v) for v in places.AREAS.values())
    assert box.execute("SELECT km(12.9352, 77.6245, NULL, 1)").fetchone()[0] is None


def test_no_location_wrapped_as_zero_is_not_a_distance():
    # live: COALESCE(here_lat(), 0) with no location shared said the best area was 8666.9 km away
    box = data_query.sandbox(Context(db.connect(":memory:"), "nobody", NOW))
    assert box.execute("SELECT km(COALESCE(here_lat(), 0), COALESCE(here_lon(), 0), 12.9352, 77.6245)"
                       ).fetchone()[0] is None
    assert box.execute("SELECT km(12.9716, 77.5946, 12.9352, 77.6245)").fetchone()[0] > 0


def test_the_router_and_the_answer_know_about_places():
    assert "doosra best kaunsa" in brain.SYSTEM_UNDERSTAND and "Koramangala ke" in brain.SYSTEM_UNDERSTAND
    assert "straight line" in brain.SYSTEM_DATA and "never claim to know traffic" in brain.SYSTEM_DATA
    for word in ("presence(", "areas(", "days(", "here_lat()", "home_city()", "km(", "PER WORKING DAY"):
        assert word in data_query.SCHEMA


def test_a_recommendation_is_worded_from_the_rows(conn):
    c = _ravi(conn)
    presence.record(conn, "r", NOW, "message", KORAMANGALA)
    sql = ("SELECT t.area, round(sum(amount) / count(DISTINCT occurred_on)) AS per_day, "
           "km(here_lat(), here_lon(), a.lat, a.lon) AS km FROM transactions t JOIN areas a ON a.area = t.area "
           "AND a.city = home_city() WHERE type = 'income' AND t.area <> here_area() GROUP BY t.area "
           "ORDER BY per_day DESC LIMIT 1")
    (best,) = data_query.run(c, sql)[1]
    reply = (f"Since Koramangala has traffic, try {best['area']}: about ₹{best['per_day']:,} a day, about "
             f"{best['km']} km away.")
    u = Understander(REGISTRY, FakeProvider([[("ask_data", {"question": "second best area", "sql": sql})]]))
    r = Renderer(FakeProvider(text=json.dumps({"language": "en-IN", "reply": reply})))
    res = brain.handle(conn, "r", "Koramangala mein traffic hai, doosra best area kaunsa hai", now=NOW,
                       understander=u, renderer=r)
    assert res.outcome.intent == "ask_data" and res.reply_user == reply and res.warnings == []
    # a distance the rows do not hold is refused
    bad = Renderer(FakeProvider(text=json.dumps({"language": "en-IN", "reply": f"Try {best['area']}, 1.5 km away."})))
    res = brain.handle(conn, "r", "doosra best area kaunsa hai", now=NOW, understander=u, renderer=bad)
    assert "1.5" not in res.reply_user


def test_now_or_today_as_a_date_string_means_the_riders_today(conn):
    """Live eval: the model wrote date('today', '-29 days'), which SQLite reads as NULL, and the answer was
    "could not find it". 'now' would be the server's UTC date. Both mean the rider's today."""
    assert rows(conn, "SELECT date('today', '-10 days') AS a, date('now') AS b, date( 'NOW' ) AS c") == [
        {"a": "2026-11-15", "b": "2026-11-25", "c": "2026-11-25"}]
    assert rows(conn, "SELECT 'today is a day' AS words") == [{"words": "today is a day"}]   # only a bare literal


def test_the_answer_prompt_never_suggests_a_reason_the_rider_did_not_give():
    assert "Koramangala has traffic" not in brain.SYSTEM_DATA
    assert "Repeat a reason only if the rider gave one" in brain.SYSTEM_DATA
    assert "Only if the rider themselves ruled out a place" in brain.SYSTEM_DATA
    assert "Only if the question was about distance" in brain.SYSTEM_DATA     # not in every answer (live eval)


@pytest.mark.parametrize("modifier,ok", [
    ("-6 days", True), ("+1 month", True), ("start of month", True), ("weekday 0", True), ("-1 day", True),
    ("day 0", False), ("start of week", False), ("-2 weeks", False), ("last month", True),   # "last": not a modifier
])
def test_a_date_modifier_sqlite_does_not_know_is_refused_not_silently_null(conn, modifier, ok):
    """Live eval: date(..., 'day 0') gave NULL, so "how many times petrol this month" was answered "0 times"."""
    sql = f"SELECT count(*) AS n FROM transactions WHERE occurred_on >= date(today(), '{modifier}')"
    if ok:
        data_query.run(ctx(conn), sql)
    else:
        with pytest.raises(data_query.QueryError, match="invalid date modifier"):
            data_query.run(ctx(conn), sql)


def test_a_failed_query_is_repaired_once_with_the_error(conn):
    bad = "SELECT area, sum(amount) AS total FROM transactions t JOIN areas a ON a.area = t.area GROUP BY area"
    good = "SELECT sum(amount) AS total FROM transactions WHERE type = 'income'"
    provider = FakeProvider([[("ask_data", {"question": "q", "sql": bad})], [("ask_data", {"question": "q", "sql": good})]])
    res = brain.handle(conn, "u", "kul kitna kamaya", now=NOW, understander=Understander(REGISTRY, provider),
                       renderer=None)
    assert res.reply_user == "From your records: 2,300." and "query_repaired" in res.warnings
    second = provider.chooses[1]["user"]
    assert "ambiguous column name: area" in second and bad in second         # the model saw its error
    assert [a["args"]["sql"] for a in res.outcome.actions if a.get("name") == "ask_data"] == [bad, good]


def test_a_repair_that_fails_again_says_so_honestly(conn):
    provider = FakeProvider([[("ask_data", {"question": "q", "sql": "SELECT nope FROM transactions"})]])
    res = brain.handle(conn, "u", "kitna", now=NOW, understander=Understander(REGISTRY, provider), renderer=None)
    assert res.reply_user == COULD_NOT_WORK_OUT and "query_repair_failed" in res.warnings
    assert len(provider.chooses) == 2                                         # one repair, not a loop


def test_a_category_that_settles_the_type_is_not_asked_about(conn):
    """Live eval: "petrol 250" sometimes came from the model with no type and the rider was asked "income or an
    expense?". Fuel is always money spent."""
    for category, kind in (("fuel", "expense"), ("repair", "expense"), ("incentive", "income"), ("savings", "saving")):
        u = Understander(REGISTRY, FakeProvider([[("log_entries", {"entries": [{"amount": 250, "category": category}]})]]))
        res = brain.handle(conn, "u", "petrol 250", now=NOW, understander=u, renderer=None)
        assert res.outcome.entries[0]["type"] == kind and res.outcome.entries[0]["status"] == "pending_confirmation"
        brain.handle(conn, "u", "nahi", now=NOW, renderer=None)
    for category in ("earnings", "other", None):       # these do not settle it: still asked
        u = Understander(REGISTRY, FakeProvider([[("log_entries", {"entries": [{"amount": 500, "category": category}]})]]))
        res = brain.handle(conn, "u", "aaj 500", now=NOW, understander=u, renderer=None)
        assert res.outcome.entries[0]["status"] == "needs_type"
        brain.handle(conn, "u", "nahi", now=NOW, renderer=None)


def test_the_answer_is_told_what_the_query_found_but_never_given_a_figure_by_it(conn):
    """Live eval: the row for "the second-best weekday" is just {weekday: Saturday}; told only that, the model
    said it "could not find" the second best. It now hears what the query looked for, digits masked."""
    sql = "SELECT weekday, round(avg(income)) AS per_day FROM days GROUP BY weekday ORDER BY per_day DESC LIMIT 1 OFFSET 1"
    out = REGISTRY.execute("ask_data", {"question": "second-best weekday, days above 1500", "sql": sql}, ctx(conn))
    assert out.facts["the_query_found"] == "second-best weekday, days above ####"
    assert brain.numbers_in(out.facts["the_query_found"]) == []


def test_a_target_what_if_always_has_the_target(conn):
    """Live eval: asked "agar sirf Indiranagar mein kaam karun to target poora hoga", the query returned only the
    area's per-day figure, and the answer claimed the target would be met without knowing it."""
    sql = "SELECT round(sum(amount) / count(DISTINCT occurred_on)) AS per_day FROM transactions WHERE type = 'income'"
    out = REGISTRY.execute("ask_data", {"question": "per day", "sql": sql}, ctx(conn))
    assert out.facts["daily_income_target_today"] == 1500
    conn.execute("DELETE FROM targets")
    out = REGISTRY.execute("ask_data", {"question": "per day", "sql": sql}, ctx(conn))
    assert out.facts["daily_income_target_today"] is None
    assert "Never say a target is met or missed without both numbers" in brain.SYSTEM_DATA


def test_no_period_means_all_records_is_in_the_schema():
    """Live eval: "Indiranagar mein Swiggy se kul kitna kamaya" was once filtered to today, answering ₹0."""
    assert "no date filter at all" in data_query.SCHEMA


def test_the_query_reads_the_target_without_writing_its_amount(conn):
    """Live eval: a what-if query wrote the target 1500 into its SQL; the number guard rightly refused it, as the
    rider never said it. target_today() gives the query the target without a number in the text."""
    assert rows(conn, "SELECT target_today() AS t") == [{"t": 1500}]
    assert "target_today()" in data_query.SCHEMA
    conn.execute("DELETE FROM targets")
    assert rows(conn, "SELECT target_today() AS t") == [{"t": None}]


def test_a_query_may_compare_with_the_riders_own_target(conn):
    """Live eval: the what-if query wrote the target 1500 in instead of calling target_today(), and the number
    guard dropped the whole question. The target is in the rider's book: a read-only query may use it."""
    sql = "SELECT count(*) AS days FROM days WHERE income >= 1500"
    u = Understander(REGISTRY, FakeProvider([[("ask_data", {"question": "q", "sql": sql})]]))
    res = brain.handle(conn, "u", "kitne din target poora hua", now=NOW, understander=u, renderer=None)
    assert res.outcome.intent == "ask_data" and res.reply_user == "From your records: 0."


def test_the_target_does_not_ground_an_entry_the_rider_never_said(conn):
    u = Understander(REGISTRY, FakeProvider([[("log_entries", {"entries": [{"type": "income", "amount": 1500}]})]]))
    res = brain.handle(conn, "u", "aaj kamai hui", now=NOW, understander=u, renderer=None)
    assert res.outcome.intent == "help" and "no_usable_action" in res.warnings


def test_a_ruled_out_place_is_not_skipped_twice():
    """Live eval: "Koramangala has traffic, next best?" removed Koramangala AND skipped a row (OFFSET 1)."""
    assert "do not ALSO skip a row with OFFSET" in data_query.SCHEMA


def test_weekday_and_month_names_work_though_sqlite_has_no_percent_a(conn):
    # live: strftime('%A', ..) is NULL in SQLite, all days grouped as one, "second best weekday" found nothing
    got = rows(conn, "SELECT strftime('%A', occurred_on) AS weekday, sum(amount) AS total FROM transactions "
                     "WHERE type = 'income' GROUP BY strftime('%A', occurred_on) ORDER BY total DESC")
    assert [(r["weekday"], r["total"]) for r in got] == [("Sunday", 1400), ("Friday", 900)]
    assert rows(conn, "SELECT STRFTIME( '%b' , '2026-11-15') AS m, strftime('%a', 'x') AS bad")[0] == {"m": "Nov", "bad": None}
    assert rows(conn, "SELECT strftime('%w', '2026-11-15') AS w")[0]["w"] in ("0", 0)


def test_today_and_month_start_in_quotes_are_still_dates(conn):
    assert rows(conn, "SELECT date('today()', '-1 day') AS a, ' month_start() ' AS b") == [
        {"a": "2026-11-24", "b": "2026-11-01"}]
