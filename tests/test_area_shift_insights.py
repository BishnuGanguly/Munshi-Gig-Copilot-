"""Insights by area and shift: each entry logged for today carries the shift (from the time) and the area (from
the app's location, when shared); pattern questions compare earnings per day worked in an area or shift, and
the fact sheet after a save says where and in which shift it was logged and which ones pay best."""
from datetime import datetime, timedelta

import pytest

from app.core import analysis, brain, dates, db, demo_data, presence, tools
from app.core.actions import REGISTRY
from app.core.brain import Understander
from app.core.registry import Context
from tests.fakes import FakeProvider

NOW = datetime(2026, 12, 9, 20, 15, tzinfo=dates.IST)          # Wednesday, 8:15 pm: the Dinner shift
TODAY = NOW.date()
KORAMANGALA = {"lat": 12.9352, "lon": 77.6245, "accuracy_m": 30}
LAST_30 = (TODAY - timedelta(days=30), TODAY)


def ago(n):
    return (TODAY - timedelta(days=n)).isoformat()


@pytest.fixture
def conn():
    c = db.connect(":memory:")
    db.ensure_user(c, "u")
    return c


def save(conn, *entries, now=NOW):
    ctx = Context(conn, "u", now)
    REGISTRY.execute("log_entries", {"entries": list(entries)}, ctx)
    return REGISTRY.commit(ctx, tools.get_pending(conn, "u", now))


def tags(conn):
    return [(r["occurred_on"], r["area"], r["shift"]) for r in
            conn.execute("SELECT occurred_on, area, shift FROM transactions ORDER BY id")]


def add(conn, day, amount, area=None, shift=None, type_="income", category="earnings"):
    tools.add_transaction(conn, "u", type_, amount, category, "Swiggy" if type_ == "income" else None, day, area, shift)


# ---------------------------------------------------------------- tagging what is saved
def test_a_save_today_carries_the_shift_and_the_area_the_phone_reported(conn):
    presence.record(conn, "u", NOW - timedelta(minutes=1), "message", KORAMANGALA)
    save(conn, {"type": "income", "amount": 800, "platform": "Swiggy"})
    assert tags(conn) == [(TODAY.isoformat(), "Koramangala", "Dinner")]


def test_without_location_the_shift_is_still_known(conn):
    save(conn, {"type": "income", "amount": 800, "platform": "Swiggy"})
    assert tags(conn) == [(TODAY.isoformat(), None, "Dinner")]


def test_an_old_location_is_not_where_the_rider_is_now(conn):
    presence.record(conn, "u", NOW - timedelta(minutes=presence.AREA_FRESH_MINUTES + 5), "message", KORAMANGALA)
    save(conn, {"type": "income", "amount": 800, "platform": "Swiggy"})
    assert tags(conn)[0][1] is None


def test_an_entry_for_another_day_gets_no_area_or_shift(conn):
    presence.record(conn, "u", NOW, "message", KORAMANGALA)
    save(conn, {"type": "income", "amount": 800, "platform": "Swiggy", "date": ago(1)})
    assert tags(conn) == [(ago(1), None, None)]          # "kal 800 mile" was not earned here, in this shift


def test_through_the_conversation_with_the_phone_s_location(conn):
    presence.record(conn, "u", NOW, "message", KORAMANGALA)      # what the pipeline records for each message
    understander = Understander(REGISTRY, FakeProvider(turns=[[("log_entries", {"entries": [
        {"type": "income", "amount": 650, "platform": "Zomato"}]})]]))
    brain.handle(conn, "u", "Zomato se 650 aaye", NOW, understander=understander)
    presence.record(conn, "u", NOW + timedelta(seconds=30), "message", KORAMANGALA)
    brain.handle(conn, "u", "haan", NOW + timedelta(seconds=30))
    assert tags(conn) == [(TODAY.isoformat(), "Koramangala", "Dinner")]


# ---------------------------------------------------------------- comparing areas and shifts
@pytest.fixture
def history(conn):
    add(conn, ago(1), 900, "Koramangala", "Dinner")
    add(conn, ago(1), 400, "Koramangala", "Lunch")
    add(conn, ago(2), 700, "Whitefield", "Dinner")
    add(conn, ago(3), 300, "Whitefield", "Lunch")
    add(conn, ago(3), 500)                                      # no area or shift: not counted
    add(conn, ago(1), 250, "Koramangala", "Morning", "expense", "fuel")
    add(conn, TODAY.isoformat(), 5000, "Whitefield", "Lunch")   # today is still going: not counted
    return conn


def test_areas_are_compared_per_day_worked_there(history):
    r = analysis.analyze(history, "u", "area", "income", *LAST_30, today=TODAY)
    assert r["rows"] == [{"name": "Koramangala", "value": 1300, "days": 1}, {"name": "Whitefield", "value": 500, "days": 2}]
    assert r["average"] is True
    assert analysis.summary_sentence(r, "area", "in the last 30 days") == \
        "In the last 30 days, by area: highest Koramangala, ₹1,300 earned a day on average. Lowest Whitefield, ₹500."


def test_shifts_are_compared_with_their_hours(history):
    r = analysis.analyze(history, "u", "shift", "income", *LAST_30, today=TODAY)
    assert r["rows"] == [{"name": "Dinner", "value": 800, "days": 2, "hours": "6-11 pm"},
                         {"name": "Lunch", "value": 350, "days": 2, "hours": "11 am-3 pm"}]
    facts = analysis.facts(r, "shift", "in the last 30 days")
    assert facts["highest"] == "Dinner" and facts["highest_minus_lowest"] == 450 and "based_on" in facts
    assert facts["measure"] == "income per day worked there, on average"


def test_areas_and_shifts_compare_earnings_only(history):
    """Fuel serves the whole day: a shift "after costs" would blame the morning for it."""
    for measure in ("costs", "after_costs"):
        r = analysis.analyze(history, "u", "shift", measure, *LAST_30, today=TODAY)
        assert r["measure"] == "income" and "Morning" not in [x["name"] for x in r["rows"]]


def test_without_enough_places_munshi_says_how_to_get_them(conn):
    add(conn, ago(1), 900, None, "Dinner")
    r = analysis.analyze(conn, "u", "area", "income", *LAST_30, today=TODAY)
    assert "Turn on Share location" in analysis.summary_sentence(r, "area", "in the last 30 days")
    r = analysis.analyze(conn, "u", "shift", "income", *LAST_30, today=TODAY)
    assert "different shifts" in analysis.summary_sentence(r, "shift", "in the last 30 days")


def test_the_model_can_ask_for_area_and_shift():
    tool = next(t for t in REGISTRY.tool_definitions() if t["name"] == "analyze")
    assert {"area", "shift"} <= set(tool["input_schema"]["properties"]["group_by"]["enum"])
    assert "which area or which shift" in brain.SYSTEM_UNDERSTAND


def test_asking_which_shift_pays_best(history):
    out = REGISTRY.execute("analyze", {"group_by": "shift"}, Context(history, "u", NOW))
    assert out.intent == "analyze" and out.facts_for == "analysis" and out.facts["highest"] == "Dinner"


# ---------------------------------------------------------------- after a save
def test_after_a_save_the_facts_say_where_and_in_which_shift_and_which_pay_best(history):
    presence.record(history, "u", NOW, "message", KORAMANGALA)
    facts = save(history, {"type": "income", "amount": 600, "platform": "Swiggy"}).facts
    assert facts["logged_in_shift"] == "Dinner" and facts["logged_in_area"] == "Koramangala"
    assert facts["today_income_this_shift"] == 600
    assert facts["best_shift_last_30_days"] == "Dinner" and facts["best_shift_income_per_day"] == 800
    assert facts["best_area_last_30_days"] == "Koramangala" and facts["best_area_income_per_day"] == 1300
    assert facts["now_in_best_shift"] is True and facts["now_in_best_area"] is True


def test_no_place_facts_for_an_entry_about_another_day(history):
    facts = save(history, {"type": "income", "amount": 600, "platform": "Swiggy", "date": ago(1)}).facts
    assert not any(k.startswith(("logged_in", "best_", "now_in")) for k in facts)


def test_the_insight_prompt_knows_about_shift_and_area():
    assert "best-paying shift or area" in brain.SYSTEM_INSIGHT


# ---------------------------------------------------------------- sample riders
@pytest.mark.parametrize("persona", demo_data.PERSONAS, ids=lambda p: p.name)
def test_every_sample_rider_has_areas_and_shifts_to_compare(persona):
    c = db.connect(":memory:")
    db.ensure_user(c, "s")
    demo_data.seed(c, "s", TODAY, persona)
    by_area = analysis.analyze(c, "s", "area", "income", *LAST_30, today=TODAY)["rows"]
    by_shift = analysis.analyze(c, "s", "shift", "income", *LAST_30, today=TODAY)["rows"]
    assert {r["name"] for r in by_area} == set(persona.areas)
    assert [r["name"] for r in by_shift] == ["Dinner", "Lunch"]
    untagged = c.execute("SELECT DISTINCT category FROM transactions WHERE shift IS NULL").fetchall()
    assert {r[0] for r in untagged} <= {"incentive", "savings", "recharge", "emi", "rent", "repair"}


def test_tags_do_not_change_the_sample_amounts():
    rows, _, _ = demo_data.generate("web-x", TODAY)
    assert len(demo_data.tag("web-x", rows)) == len(rows)
    assert demo_data.generate("web-x", TODAY)[0] == rows


def test_a_sample_profile_needs_known_areas():
    from dataclasses import replace
    with pytest.raises(ValueError, match="localities of Bengaluru"):
        replace(demo_data.PERSONAS[0], areas=["Atlantis"]).check()
    with pytest.raises(ValueError, match="unknown city"):
        replace(demo_data.PERSONAS[0], city="Gotham").check()


@pytest.mark.sqlite_only
def test_migration_9_adds_area_and_shift_to_entries():
    c = db.connect(":memory:")
    cols = {r["name"] for r in c.execute("PRAGMA table_info(transactions)")}
    assert {"area", "shift"} <= cols and db.SCHEMA_VERSION >= 9
