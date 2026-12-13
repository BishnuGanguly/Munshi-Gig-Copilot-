"""change_data: the model writes one UPDATE or DELETE; it runs only on a copy, what it would change is checked
and read back, and only a yes applies that diff (by id, all or nothing). Includes what a judge would try."""
from datetime import datetime

import pytest

from app.core import brain, data_change, dates, db, tools
from app.core.actions import REGISTRY
from app.core.brain import Understander, ungrounded_numbers
from app.core.registry import Context
from tests.fakes import FakeProvider

NOW = datetime(2026, 11, 25, 20, 0, tzinfo=dates.IST)


@pytest.fixture
def conn():
    c = db.connect(":memory:")
    for u in ("u", "other"):
        db.ensure_user(c, u)
    tools.add_transaction(c, "u", "income", 900, "earnings", "Zomato", "2026-11-24")
    tools.add_transaction(c, "u", "income", 700, "earnings", "Zomato", "2026-11-24")
    tools.add_transaction(c, "u", "expense", 250, "fuel", None, "2026-11-15")
    tools.add_transaction(c, "u", "expense", 30, "food", None, "2026-11-20")
    tools.add_transaction(c, "u", "expense", 40, "food", None, "2026-11-21")
    tools.add_transaction(c, "u", "income", 1400, "earnings", "Swiggy", "2026-11-25")       # the last entry
    tools.add_transaction(c, "other", "income", 5000, "earnings", "Zomato", "2026-11-24")
    return c


def ctx(conn):
    return Context(conn, "u", NOW)


def book(conn, user="u"):
    return [tuple(r) for r in conn.execute(
        "SELECT type, amount, category, platform, occurred_on FROM transactions WHERE user_id = ? ORDER BY id", (user,))]


def say(conn, text, sql=None, understander=None):
    u = understander or Understander(REGISTRY, FakeProvider([[("change_data", {"request": text, "sql": sql})]]))
    return brain.handle(conn, "u", text, now=NOW, understander=u, renderer=None)


# ---------------------------------------------------------------- the flow
def test_yesterdays_entries_change_app_after_a_yes(conn):
    before = book(conn)
    r = say(conn, "kal ki saari Zomato entries Swiggy ki thi",
            "UPDATE transactions SET platform = 'Swiggy' WHERE platform = 'Zomato' AND occurred_on = date(today(), '-1 day')")
    assert r.outcome.intent == "change" and r.reply_user.startswith("Change 2 entries:")
    assert "income ₹900 from Zomato (yesterday) -> income ₹900 from Swiggy (yesterday)" in r.reply_user
    assert book(conn) == before                                      # nothing changes before the yes
    r = brain.handle(conn, "u", "haan", now=NOW, renderer=None)
    assert r.outcome.reply == "Done. 2 entries updated."
    assert [p for t, a, c, p, d in book(conn) if d == "2026-11-24"] == ["Swiggy", "Swiggy"]
    assert book(conn, "other") == [("income", 5000.0, "earnings", "Zomato", "2026-11-24")]   # untouched


def test_an_older_entry_gets_the_amount_the_rider_said(conn):
    say(conn, "15 tareekh wali petrol entry 300 ki thi",
        "UPDATE transactions SET amount = 300 WHERE category = 'fuel' AND occurred_on = '2026-11-15'")
    brain.handle(conn, "u", "yes", now=NOW, renderer=None)
    assert ("expense", 300.0, "fuel", None, "2026-11-15") in book(conn)


def test_several_entries_deleted_after_a_yes_and_kept_after_a_no(conn):
    r = say(conn, "chai wale saare kharche hata do", "DELETE FROM transactions WHERE category = 'food'")
    assert r.reply_user.startswith("Delete 2 entries: delete expense ₹30 on food")
    brain.handle(conn, "u", "nahi", now=NOW, renderer=None)
    assert len(book(conn)) == 6
    say(conn, "chai wale saare kharche hata do", "DELETE FROM transactions WHERE category = 'food'")
    brain.handle(conn, "u", "haan", now=NOW, renderer=None)
    assert len(book(conn)) == 4 and not [r for r in book(conn) if r[2] == "food"]


def test_a_type_change_moves_the_category_with_it_or_is_refused(conn):
    r = say(conn, "kal wali 900 income nahi expense thi",
            "UPDATE transactions SET type = 'expense' WHERE amount = 900 AND occurred_on = '2026-11-24'")
    assert "change_refused" in r.warnings[0] and "does not fit" in r.warnings[0]     # an expense "earnings"


def test_entries_changed_after_the_read_back_are_not_overwritten(conn):
    say(conn, "15 tareekh wali petrol entry 300 ki thi",
        "UPDATE transactions SET amount = 300 WHERE category = 'fuel'")
    conn.execute("UPDATE transactions SET amount = 260 WHERE category = 'fuel'")          # changed meanwhile
    r = brain.handle(conn, "u", "haan", now=NOW, renderer=None)
    assert "changed nothing" in r.outcome.reply and ("expense", 260.0, "fuel", None, "2026-11-15") in book(conn)


def test_nothing_matched_is_said_plainly(conn):
    r = say(conn, "Uber wali entry hatao", "DELETE FROM transactions WHERE platform = 'Uber'")
    assert r.reply_user.startswith("I found no saved entry like that") and not tools.get_pending(conn, "u", NOW)


# ---------------------------------------------------------------- what a judge would try
@pytest.mark.parametrize("sql, problem", [
    ("DROP TABLE transactions", "only UPDATE"),
    ("DELETE FROM users WHERE 1 = 1", "only UPDATE"),
    ("UPDATE transactions SET user_id = 'other' WHERE 1 = 1", "no entry matched"),     # only editable columns count
    ("UPDATE transactions SET id = id + 1000 WHERE 1 = 1", "may not add entries"),
    ("UPDATE transactions SET amount = 300", "needs a WHERE"),
    ("UPDATE transactions SET amount = 300 WHERE 1 = 1; DELETE FROM transactions WHERE 1 = 1", "one statement"),
    ("DELETE FROM transactions WHERE id IN (SELECT id FROM messages)", "no such table"),  # only entries are copied
    ("UPDATE transactions SET amount = 999999 WHERE category = 'fuel'", "outside"),
    ("UPDATE transactions SET platform = 'HackerApp' WHERE category = 'fuel'", "not one Munshi knows"),
    ("UPDATE transactions SET occurred_on = '2027-01-01' WHERE category = 'fuel'", "future"),
    ("UPDATE transactions SET type = 'loan' WHERE category = 'fuel'", "not income, expense or saving"),
    ("DELETE FROM transactions WHERE 1 = 1", "at most 20"),
])
def test_unsafe_changes_are_refused(conn, sql, problem):
    for i in range(20):
        tools.add_transaction(conn, "u", "income", 100 + i, "earnings", "Uber", "2026-11-01")
    before = book(conn)
    with pytest.raises(data_change.ChangeError, match=problem):
        changes = data_change.dry_run(ctx(conn), sql)
        data_change.check(changes, NOW.date())
    assert book(conn) == before


def test_another_riders_rows_are_not_even_in_the_copy(conn):
    changes = data_change.dry_run(ctx(conn), "DELETE FROM transactions WHERE amount = 5000")
    assert changes == []


def test_an_amount_being_set_must_be_one_the_rider_said_however_small():
    sql = "UPDATE transactions SET amount = 50 WHERE category = 'food' AND amount = 30"
    assert ungrounded_numbers({"sql": sql}, "chai wala kharcha 30 nahi 50 tha") == []
    assert ungrounded_numbers({"sql": sql}, "chai wala kharcha galat hai") == ["50"]     # 30 is only a filter


def test_the_model_gets_the_route_and_the_rule():
    assert "change_data" in brain.SYSTEM_UNDERSTAND and "older entry" in brain.SYSTEM_UNDERSTAND.lower() \
        or "OLDER entry" in brain.SYSTEM_UNDERSTAND


def test_entries_may_be_picked_by_amounts_said_earlier():
    """Live eval: "kal wali dono Zomato entries Swiggy ki thi" picked them with amount IN (900, 700), amounts said
    in an earlier message; the guard dropped the whole change. Picking is safe: the result is read back."""
    sql = "UPDATE transactions SET platform = 'Swiggy' WHERE amount IN (900, 700)"
    assert ungrounded_numbers({"sql": sql}, "kal wali dono Zomato entries Swiggy ki thi") == []
    assert ungrounded_numbers({"sql": "DELETE FROM transactions WHERE amount = 1200"}, "woh entry hatao") == []
    assert ungrounded_numbers({"sql": "UPDATE transactions SET amount = 1200 WHERE amount = 900"}, "galat hai") == ["1200"]


def test_today_in_quotes_still_means_today(conn):
    """Live eval: date('today()', '-1 day') is NULL in SQLite, and "kal wali dono Zomato entries Swiggy ki thi"
    matched nothing."""
    changes = data_change.dry_run(ctx(conn), "UPDATE transactions SET platform = 'Swiggy' WHERE platform = 'Zomato' "
                                             "AND occurred_on = date('today()', '-1 day')")
    assert len(changes) == 2
    assert len(data_change.dry_run(ctx(conn), "DELETE FROM transactions WHERE occurred_on >= 'month_start()' "
                                              "AND category = 'food'")) == 2


@pytest.mark.parametrize("sql", [
    "UPDATE transactions SET amount = 650 WHERE user_id = :user AND platform = 'Zomato' AND type = 'income' "
    "AND occurred_on = date(today(), '-1 day')",
    "UPDATE transactions SET amount = 650 WHERE id = (SELECT id FROM transactions WHERE platform = 'Zomato' "
    "AND type = 'income' AND occurred_on = date(today(), '-1 day') ORDER BY created_at DESC LIMIT 1)",
    "UPDATE transactions SET amount = 650 WHERE user_id = ? AND platform = 'Zomato' AND amount = 900",
])
def test_a_change_naming_user_id_or_created_at_still_runs(conn, sql):
    """Live (finale day): "Change yesterday Zomato income to 650" named user_id / created_at, which the copy did
    not have, and the rider heard "I could not make that change safely"."""
    changes = data_change.dry_run(ctx(conn), sql)
    assert changes and all(ch["after"]["amount"] == 650 for ch in changes)
    assert all(ch["before"]["platform"] == "Zomato" for ch in changes)


def test_a_change_that_does_not_run_is_asked_again_with_its_error(conn):
    bad = "UPDATE transactions SET amount = 650 WHERE platform = 'Zomato' AND amount = 900 AND nope = 1"
    good = "UPDATE transactions SET amount = 650 WHERE platform = 'Zomato' AND amount = 900"
    provider = FakeProvider([[("change_data", {"request": "x", "sql": bad})],
                             [("change_data", {"request": "x", "sql": good})]])
    r = brain.handle(conn, "u", "kal Zomato wali 900 ki entry 650 karo", now=NOW,
                     understander=Understander(REGISTRY, provider), renderer=None)
    assert r.outcome.intent == "change" and "-> income ₹650 from Zomato" in r.reply_user
    assert "no such column: nope" in [q for q in provider.requests if q["kind"] == "choose"][1]["user"]


# ---------------------------------------------------------------- when the model's statement fails
BROKEN = "UPDATE transactions SET amount = 650 WHERE nope = 1"


@pytest.mark.parametrize("text", ["Yesterday Zomato entry of 700 should be 650",
                                  "कल का ज़ोमैटो 700 से 650 होना चाहिए।",
                                  "kal Zomato wali 700 ki entry 650 karo"])
def test_a_failed_statement_falls_back_to_the_riders_words(conn, text):
    """Finale: "Yesterday Zomato entry of 610 should be 650" was refused on the Space, in English and Hindi."""
    provider = FakeProvider([[("change_data", {"request": "x", "sql": BROKEN})]] * 2)
    r = brain.handle(conn, "u", text, now=NOW, understander=Understander(REGISTRY, provider), renderer=None)
    assert r.outcome.intent == "change" and "change_from_words" in r.warnings
    assert "income ₹700 from Zomato (yesterday) -> income ₹650 from Zomato (yesterday)" in r.reply_user
    brain.handle(conn, "u", "haan", now=NOW, renderer=None)
    assert sorted(a for t, a, c, p, d in book(conn) if p == "Zomato") == [650.0, 900.0]


def test_a_statement_that_matches_nothing_falls_back_too(conn):
    sql = "UPDATE transactions SET amount = 650 WHERE platform = 'zomato' AND amount = 900"
    r = say(conn, "Yesterday Zomato 900 should be 650", sql)
    assert "-> income ₹650 from Zomato (yesterday)" in r.reply_user


@pytest.mark.parametrize("text", ["Zomato should be 650",                 # two Zomato entries: which one?
                                  "make it 650",                          # nothing says which entry
                                  "yesterday Zomato 123 should be 650"])  # no entry of 123 -> 2 unknown amounts
def test_words_that_do_not_single_out_one_entry_change_nothing(conn, text):
    assert data_change.from_words(ctx(conn), text) == []


def test_one_app_entry_on_the_day_needs_only_the_new_amount(conn):
    changes = data_change.from_words(ctx(conn), "today Swiggy was really 1500")
    assert [(c["before"]["amount"], c["after"]["amount"]) for c in changes] == [(1400.0, 1500.0)]
