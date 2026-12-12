"""A day (or an app, or a week) where more was spent than earned. Reported from a voice test: ₹500 earned and
₹800 spent was told as "a profit of 300" and taken off the daily target.

The rule everywhere: a loss is a positive amount with its own words ("a loss of ₹300 (spent more than earned)"),
never a negative number. A rewording drops a minus sign easily, and the number guard now counts signs.
"""
import random
import re
from datetime import date, datetime, timedelta

import pytest

from app.core import analysis, brain, dates, db, insights, suggestions, tools
from app.core.actions import REGISTRY, answer_query, daily_summary, platform_report
from app.core.brain import Renderer, Understander, numbers_in
from app.core.registry import Context
from app.core.validate import Query
from tests.fakes import FakeProvider, rendering

TODAY = date(2026, 11, 25)
NOW = datetime(2026, 11, 25, 20, 0, tzinfo=dates.IST)
NEGATIVE_MONEY = re.compile(r"[-−]\s?₹|₹\s?[-−]")


def negatives(value) -> list[str]:
    return [n for n in numbers_in(value) if n.startswith("-")]


@pytest.fixture
def conn():
    c = db.connect(":memory:")
    db.ensure_user(c, "u")
    return c


def ctx(conn):
    return Context(conn, "u", NOW)


def add(conn, kind, amount, day=TODAY, category=None, platform=None):
    tools.add_transaction(conn, "u", kind, amount, category or ("earnings" if kind == "income" else "fuel"),
                          platform, day.isoformat())


# ---------------------------------------------------------------- the reported case
def test_the_reported_day_500_in_800_out_is_a_loss_and_the_target_is_about_income(conn):
    tools.set_target(conn, "u", 1500, TODAY)
    entries = [{"type": "income", "amount": 500, "category": "earnings", "platform": "Swiggy", "date": "2026-11-25"},
               {"type": "expense", "amount": 800, "category": "fuel", "platform": None, "date": "2026-11-25"}]
    for e in entries:
        add(conn, e["type"], e["amount"], category=e["category"], platform=e["platform"])
    line = insights.after_save(conn, "u", TODAY, entries, income_before=0)
    assert line == "Today ₹500 in, ₹800 spent: ₹300 more spent than earned. ₹1,000 to your target."
    facts = insights.facts_after_save(conn, "u", TODAY, entries, income_before=0)
    assert facts["today_spent_more_than_earned_by"] == 300 and facts["short_of_target_by"] == 1000
    assert "today_after_costs" not in facts and negatives(facts) == []

    report = daily_summary(ctx(conn), TODAY, "today")
    assert "A loss of ₹300 (spent more than earned)" in report and "₹1,000 short of your ₹1,500 target" in report
    assert not NEGATIVE_MONEY.search(report)
    p = tools.target_progress(conn, "u", TODAY)
    assert (p["income"], p["remaining"], p["met"]) == (500, 1000, False)


def test_through_the_brain_a_loss_is_said_as_a_loss(conn):
    """The rider logs both, says yes, and asks for the day: the model's wording is checked by the guard."""
    tools.set_target(conn, "u", 1500, TODAY)
    router = FakeProvider(turns=[[("log_entries", {"entries": [
        {"type": "income", "amount": 500, "category": "earnings", "platform": "Swiggy"},
        {"type": "expense", "amount": 800, "category": "fuel"}]})], [("query_summary", {"kind": "summary"})]])
    say = lambda text, r=None: brain.handle(conn, "u", text, NOW, understander=Understander(REGISTRY, router),
                                            renderer=r)
    say("aaj Swiggy se 500 aaye aur petrol 800 ka")
    saved = say("haan")
    assert "₹300 more spent than earned" in saved.outcome.reply
    summary = say("aaj ka hisaab")
    assert "a loss of ₹300" in summary.outcome.reply.lower()


def test_a_rewording_that_flips_a_loss_into_a_minus_or_a_gain_number_is_refused():
    english = "Today: income ₹500. Expenses ₹800 (fuel ₹800). A loss of ₹300 (spent more than earned)."
    flipped = Renderer(FakeProvider(text=rendering("hi-Latn", "Aaj ₹500 aaye, ₹800 kharcha. Profit ₹-300.")))
    reply, _, warnings = flipped.render(english, "aaj ka hisaab")
    assert reply == english and warnings and "-300" in warnings[0]
    good = Renderer(FakeProvider(text=rendering("hi-Latn", "Aaj ₹500 aaye, ₹800 kharcha. ₹300 ka nuksaan.")))
    assert good.render(english, "aaj ka hisaab")[0].endswith("₹300 ka nuksaan.")


def test_the_sign_guard_ignores_dashes_that_are_not_signs():
    assert numbers_in("2026-11-25, Mon-Fri, 1400-200, 24-hour") == ["2026", "11", "25", "1400", "200", "24"]
    assert numbers_in("loss -₹300, ₹-50, −20, Rs. -5") == ["-300", "-50", "-20", "-5"]
    assert numbers_in(-300.0) == ["-300"]


def test_a_rider_saying_minus_for_an_expense_is_still_that_amount():
    assert brain.ungrounded_numbers({"entries": [{"amount": 250}]}, "petrol -250") == []


def test_a_past_day_at_a_loss(conn):
    yesterday = TODAY - timedelta(days=1)
    add(conn, "income", 400, yesterday)
    add(conn, "expense", 650, yesterday)
    entries = [{"type": "expense", "amount": 650, "category": "fuel", "platform": None, "date": yesterday.isoformat()}]
    facts = insights.facts_after_save(conn, "u", TODAY, entries, income_before=0)
    assert facts["that_day_spent_more_than_earned_by"] == 250 and negatives(facts) == []
    assert insights.after_save(conn, "u", TODAY, entries, 0) == "Yesterday you spent ₹250 more than you earned: a loss."
    add(conn, "income", 100, TODAY - timedelta(days=5))
    add(conn, "expense", 300, TODAY - timedelta(days=5))
    older = [{"type": "expense", "amount": 300, "category": "fuel", "platform": None, "date": "2026-11-20"}]
    assert insights.after_save(conn, "u", TODAY, older, 0) == "On 20 Nov you spent ₹200 more than you earned: a loss."


def test_an_app_that_costs_more_than_it_pays(conn):
    add(conn, "income", 300, category="earnings", platform="Zomato")
    add(conn, "expense", 450, category="penalty", platform="Zomato")
    add(conn, "income", 900, category="earnings", platform="Swiggy")
    text = platform_report(ctx(conn), "today", TODAY, TODAY, "today")
    assert "Zomato a loss of ₹150 (spent more than earned)" in text and "Swiggy net ₹900" in text
    q = answer_query(ctx(conn), Query("profit", "today", None, "Zomato"))
    assert "a loss of ₹150" in q and not NEGATIVE_MONEY.search(q)


def test_comparing_days_after_costs_names_a_loss_day_as_one(conn):
    for d, inc, exp in ((20, 1200, 300), (21, 400, 700), (22, 900, 200)):
        add(conn, "income", inc, date(2026, 11, d))
        add(conn, "expense", exp, date(2026, 11, d))
    result = analysis.analyze(conn, "u", "day", "after_costs", TODAY - timedelta(days=10), TODAY, today=TODAY)
    sentence = analysis.summary_sentence(result, "day", "in the last 10 days")
    assert "Lowest" in sentence and "a loss of ₹300" in sentence and not NEGATIVE_MONEY.search(sentence)
    facts = analysis.facts(result, "day", "in the last 10 days")
    assert facts["lowest_loss"] == 300 and negatives(facts) == []
    assert any(r.get("loss") == 300 for r in facts["rows"])


def test_a_platform_suggestion_never_states_a_negative_per_day(conn):
    for i in range(6):
        d = TODAY - timedelta(days=i + 1)
        add(conn, "income", 1000, d, platform="Swiggy")
        add(conn, "income", 100, d, platform="Zomato")
        add(conn, "expense", 250, d, category="penalty", platform="Zomato")
    c = suggestions.platform_per_day(conn, "u", TODAY)
    assert c is not None and "Zomato loses you ₹150" in c.sentence
    assert c.facts["other_platform_loss_per_working_day"] == 150 and negatives(c.facts) == []


@pytest.mark.parametrize("seed", range(8))
def test_no_answer_ever_states_negative_money(conn, seed):
    """Random books full of loss days: every fixed sentence and every fact for the model is checked."""
    rng = random.Random(seed)
    for i in range(30):
        d = TODAY - timedelta(days=i)
        for _ in range(rng.randint(0, 3)):
            add(conn, "income", rng.choice([200, 500, 900, 1400]), d, platform=rng.choice(["Swiggy", "Zomato", "Uber"]))
        for _ in range(rng.randint(0, 3)):
            add(conn, "expense", rng.choice([150, 400, 800, 1200]), d, category=rng.choice(["fuel", "food", "penalty"]),
                platform=rng.choice([None, "Zomato"]))
    tools.set_target(conn, "u", 1200, TODAY - timedelta(days=40))
    c = ctx(conn)
    texts, facts = [], []
    for kind in ("earnings", "spending", "profit", "platform_breakdown", "summary", "savings"):
        for period in ("today", "yesterday", "this_week", "last_week", "this_month", "last_30_days", "all"):
            texts.append(answer_query(c, Query(kind, period, None, None)))
            texts.append(answer_query(c, Query(kind, period, None, "Zomato")))
    for group in analysis.GROUPS:
        for measure in analysis.MEASURES:
            r = analysis.analyze(conn, "u", group, measure, TODAY - timedelta(days=30), TODAY, today=TODAY)
            texts.append(analysis.summary_sentence(r, group, "in the last 30 days"))
            facts.append(analysis.facts(r, group, "in the last 30 days"))
    for d in range(4):
        day = (TODAY - timedelta(days=d)).isoformat()
        entries = [{"type": "expense", "amount": 150, "category": "fuel", "platform": None, "date": day}]
        texts.append(insights.after_save(conn, "u", TODAY, entries, 0))
        facts.append(insights.facts_after_save(conn, "u", TODAY, entries, 0))
    for cand in suggestions.candidates(conn, "u", TODAY):
        texts.append(cand.sentence)
        facts.append(cand.facts)
    bad = [t for t in texts if NEGATIVE_MONEY.search(t) or negatives(t)]
    assert bad == []
    assert [f for f in facts if negatives(f)] == []


def test_a_day_with_only_costs_so_far_is_not_called_a_loss(conn):
    """Live eval: "petrol 250" first thing in the day was told as "aaj ₹250 ka nuksaan". Nothing earned yet is
    not a loss; the costs are the fact."""
    entries = [{"type": "expense", "amount": 250, "category": "fuel", "platform": None, "date": TODAY.isoformat()}]
    add(conn, "expense", 250)
    facts = insights.facts_after_save(conn, "u", TODAY, entries, income_before=0)
    assert facts["today_costs"] == 250 and not any("spent_more" in k or "loss" in k for k in facts)
    yesterday = TODAY - timedelta(days=1)
    past = [dict(entries[0], date=yesterday.isoformat())]
    add(conn, "expense", 400, day=yesterday, category="repair")
    facts = insights.facts_after_save(conn, "u", TODAY, past, income_before=0)
    assert facts["that_day_costs"] == 400 and not any("spent_more" in k for k in facts)
    # the fixed English line, when no expense insight applies
    assert "loss" not in insights.after_save(conn, "u", TODAY, past, income_before=0)
    assert insights.after_save(conn, "u", TODAY, past, income_before=0) == "Yesterday's costs: ₹400."
