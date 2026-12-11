"""Suggestions: code finds candidates in a few fixed categories and computes every number; the model picks
which one to give and words it; a guard refuses any choice or number that was not offered."""
import json
from datetime import date, datetime, timedelta

import pytest

from app.core import brain, dates, db, demo_data, suggestions, tools
from app.core.actions import NO_SUGGESTION, REGISTRY
from app.core.brain import SYSTEM_RENDER, SYSTEM_SUGGEST, Renderer, Understander
from app.core.registry import ActionError, Context
from tests.fakes import FakeProvider, rendering

TODAY = date(2026, 11, 30)                          # a Monday
NOW = datetime(2026, 11, 30, 20, 0, tzinfo=dates.IST)


def ago(n):
    return TODAY - timedelta(days=n)


def book():
    conn = db.connect(":memory:")
    db.ensure_user(conn, "u")
    return conn


def add(conn, n_days_ago, type_, amount, category=None, platform=None):
    tools.add_transaction(conn, "u", type_, amount, category or ("earnings" if type_ == "income" else "other"),
                          platform, ago(n_days_ago).isoformat())


def find(conn, finder):
    return finder(conn, "u", TODAY)


# ================================================================== the categories, one by one
def weekdays(conn, monday=800, wednesday=1200, saturday=2000):
    for week in (0, 1):                                    # today is Monday 30 Nov
        add(conn, 7 * week + 7, "income", monday)           # Mondays 23 and 16 Nov
        add(conn, 7 * week + 2, "income", saturday)         # Saturdays 28 and 21 Nov
        add(conn, 7 * week + 5, "income", wednesday)        # Wednesdays 25 and 18 Nov


def test_rest_day():
    conn = book()
    weekdays(conn)
    c = find(conn, suggestions.rest_day)
    assert c.facts == {"cheapest_day_to_rest": "Monday", "that_day_average_income": 800, "best_day": "Saturday",
                       "best_day_average_income": 2000, "difference_per_day": 1200, "based_on": "the last 30 days"}
    assert c.sentence == ("If you take a day off, Monday costs you least: ₹800 on average a working day, "
                          "against ₹2,000 on Saturday.")


def test_no_rest_day_when_days_are_similar_or_too_few():
    conn = book()
    weekdays(conn, monday=1700, wednesday=1800, saturday=2000)
    assert find(conn, suggestions.rest_day) is None
    conn = book()
    add(conn, 2, "income", 2000)
    add(conn, 7, "income", 800)
    assert find(conn, suggestions.rest_day) is None


def daily(conn, fuel_before=150, fuel_recent=250, income=1000, extra=None):
    for n in range(1, 29):
        add(conn, n, "income", income)
        add(conn, n, "expense", fuel_recent if n <= 7 else fuel_before, "fuel")
    for args in extra or []:
        add(conn, *args)


def test_rising_cost():
    conn = book()
    daily(conn)
    c = find(conn, suggestions.rising_cost)
    assert c.facts == {"cost": "fuel", "spent_last_7_days": 1750, "share_of_earnings_last_7_days_percent": 25,
                       "share_of_earnings_before_percent": 15, "more_than_a_usual_week": 700,
                       "based_on": "the last 7 days against the 21 days before"}
    assert c.at_stake == 700 and c.sentence.startswith("Fuel took 25% of your earnings in the last 7 days, up from 15%")


def test_a_one_off_or_a_fixed_due_is_not_a_rising_cost():
    conn = book()
    daily(conn, fuel_recent=150, extra=[(2, "expense", 900, "repair"), (3, "expense", 3000, "emi")])
    assert find(conn, suggestions.rising_cost) is None


def test_a_steady_cost_is_not_rising():
    conn = book()
    daily(conn, fuel_recent=155)
    assert find(conn, suggestions.rising_cost) is None


def target(conn, amount):
    tools.set_target(conn, "u", amount, ago(40))


def test_a_target_rarely_reached():
    conn = book()
    target(conn, 2000)
    for n in range(1, 8):
        add(conn, n, "income", 1200)
    c = find(conn, suggestions.target_fit)
    assert c.facts == {"daily_target": 2000, "days_reached": 0, "working_days": 7, "usual_working_day_income": 1200,
                       "target_minus_usual_day": 800}
    assert "a target near that may be easier to keep" in c.sentence


def test_a_target_always_beaten():
    conn = book()
    target(conn, 1000)
    for n in range(1, 8):
        add(conn, n, "income", 1500)
    c = find(conn, suggestions.target_fit)
    assert c.facts["usual_day_minus_target"] == 500 and "A higher target could push you further" in c.sentence


@pytest.mark.parametrize("incomes, target_amount", [([1300, 900] * 3 + [1300], 1200), ([1200] * 3, 2000)])
def test_no_target_suggestion_when_it_fits_or_data_is_thin(incomes, target_amount):
    conn = book()
    target(conn, target_amount)
    for n, amount in enumerate(incomes, start=1):
        add(conn, n, "income", amount)
    assert find(conn, suggestions.target_fit) is None
    assert find(book(), suggestions.target_fit) is None                 # no target at all


def test_platform_per_day():
    conn = book()
    for n in range(1, 6):
        add(conn, n, "income", 1000, platform="Swiggy")
        add(conn, n, "income", 500, platform="Zomato")
    add(conn, 2, "expense", 100, "penalty", "Zomato")
    c = find(conn, suggestions.platform_per_day)
    assert c.facts["best_platform"] == "Swiggy" and c.facts["best_platform_per_working_day"] == 1000
    assert c.facts["other_platform_per_working_day"] == 480 and c.facts["difference_per_day"] == 520


def test_no_platform_suggestion_when_they_pay_alike():
    conn = book()
    for n in range(1, 6):
        add(conn, n, "income", 1000, platform="Swiggy")
        add(conn, n, "income", 950, platform="Zomato")
    assert find(conn, suggestions.platform_per_day) is None


def test_penalties():
    conn = book()
    add(conn, 3, "expense", 100, "penalty", "Zomato")
    add(conn, 9, "expense", 100, "penalty", "Zomato")
    add(conn, 20, "expense", 500, "penalty", "Zomato")                 # outside the 14 days
    c = find(conn, suggestions.penalties)
    assert c.facts == {"platform": "Zomato", "penalties_last_14_days": 200, "times": 2, "based_on": "the last 14 days"}
    assert "(2 times)" in c.sentence


def test_one_small_penalty_is_not_worth_a_suggestion():
    conn = book()
    add(conn, 3, "expense", 50, "penalty", "Zomato")
    assert find(conn, suggestions.penalties) is None


def test_candidates_are_ranked_by_money_at_stake():
    conn = book()
    daily(conn, extra=[(3, "expense", 100, "penalty", "Zomato"), (5, "expense", 100, "penalty", "Zomato")])
    found = suggestions.candidates(conn, "u", TODAY)
    assert [c.at_stake for c in found] == sorted((c.at_stake for c in found), reverse=True)
    assert {"rising_cost", "penalties"} <= {c.id for c in found}


def test_every_number_in_a_sentence_is_one_of_its_facts():
    """What makes the fixed sentence safe to say, and the guard able to check the model."""
    for user in ("a", "b", "c", "d"):
        conn = db.connect(":memory:")
        db.ensure_user(conn, user)
        demo_data.seed(conn, user, TODAY)
        for c in suggestions.candidates(conn, user, TODAY):
            pool = brain.numbers_in(c.facts)
            for n in brain.numbers_in(brain.normalize_digits(c.sentence)):
                assert brain._is_grounded(n, pool), (c.id, n, c.sentence)


def test_no_sentence_gives_orders():
    conn = db.connect(":memory:")
    db.ensure_user(conn, "a")
    demo_data.seed(conn, "a", TODAY)
    for c in suggestions.candidates(conn, "a", TODAY):
        assert not any(w in c.sentence.lower() for w in ("should", "must", "have to"))


# ================================================================== the action
def run(conn, **args):
    return REGISTRY.execute("suggest", args, Context(conn, "u", NOW))


def test_too_little_data_says_so():
    out = run(book())
    assert out.reply == NO_SUGGESTION and out.facts is None and out.intent == "suggest"


def test_the_action_offers_every_candidate_and_defaults_to_the_most_at_stake():
    conn = book()
    daily(conn, extra=[(3, "expense", 100, "penalty", "Zomato"), (5, "expense", 100, "penalty", "Zomato")])
    found = suggestions.candidates(conn, "u", TODAY)
    out = run(conn)
    assert [s["id"] for s in out.facts["suggestions"]] == [c.id for c in found]
    assert next(iter(out.choices)) == found[0].id and out.reply == found[0].sentence
    assert out.facts["rider_asked_about"] == "any" and out.facts_for == "suggestion"


def test_a_topic_changes_the_default():
    conn = book()
    daily(conn, extra=[(3, "expense", 100, "penalty", "Zomato"), (5, "expense", 100, "penalty", "Zomato")])
    out = run(conn, topic="penalties")
    assert next(iter(out.choices)) == "penalties" and out.facts["rider_asked_about"] == "penalties"


def test_a_topic_with_nothing_found_falls_back_to_the_top_one():
    conn = book()
    daily(conn)
    out = run(conn, topic="platform")
    assert next(iter(out.choices)) == suggestions.candidates(conn, "u", TODAY)[0].id


def test_arguments_are_checked():
    with pytest.raises(ActionError):
        run(book(), topic="lottery")


# ================================================================== the model chooses, guarded
@pytest.fixture
def offer():
    conn = book()
    daily(conn, extra=[(3, "expense", 100, "penalty", "Zomato"), (5, "expense", 100, "penalty", "Zomato")])
    return run(conn)


def choose(chose, reply, *fallback):
    return json.dumps({"chose": chose, "language": "hi-Latn", "reply": reply}), *fallback


def test_the_models_choice_is_used(offer):
    p = FakeProvider(texts=choose("penalties", "Zomato penalty pichhle 14 din mein ₹200, 2 baar. Bachne se paisa bachega."))
    r = Renderer(p)
    reply, lang, warnings, chosen = r.render_suggestion(offer.reply, offer.facts, offer.choices, "penalty kaise kam ho")
    assert chosen == "penalties" and warnings == [] and lang == "hi-Latn" and reply.startswith("Zomato penalty")
    assert p.completes[0]["system"] == SYSTEM_SUGGEST and '"rising_cost"' in p.completes[0]["user"]
    assert "penalty kaise kam ho" in p.completes[0]["user"]


@pytest.mark.parametrize("chose, reply, why", [
    ("penalties", "Zomato penalty ₹700 gaya.", "not in its facts: 700"),            # another suggestion's number
    ("penalties", "Zomato penalty ₹999.", "not in its facts: 999"),                # invented
    ("lottery", "Lottery khelo.", "not one of the suggestions found"),             # an id we never offered
    ("", "Kuch bhi.", "not one of the suggestions found"),                         # no id at all
])
def test_a_choice_that_was_not_offered_is_refused(offer, chose, reply, why):
    fallback = rendering("hi-Latn", "Pichhle 7 din mein petrol kamai ka 25% gaya.")
    p = FakeProvider(texts=[*choose(chose, reply), fallback])
    out, _, warnings, chosen = Renderer(p).render_suggestion(offer.reply, offer.facts, offer.choices, "x")
    assert chosen == next(iter(offer.choices)) and out == "Pichhle 7 din mein petrol kamai ka 25% gaya."
    assert warnings[0].startswith("suggestion_not_used") and why in warnings[0]
    assert [c["system"] for c in p.completes] == [SYSTEM_SUGGEST, SYSTEM_RENDER]


def test_too_long_to_speak_is_refused(offer):
    long = "Zomato penalty ₹200. " + "Bahut zaroori baat hai. " * 12
    p = FakeProvider(texts=[*choose("penalties", long), rendering("hi-Latn", "Theek.")])
    assert "too long" in Renderer(p).render_suggestion(offer.reply, offer.facts, offer.choices, "x")[2][0]


def test_a_provider_that_is_down_leaves_the_default_in_english(offer):
    p = FakeProvider(raises=RuntimeError("503"))
    reply, lang, warnings, chosen = Renderer(p).render_suggestion(offer.reply, offer.facts, offer.choices, "x")
    assert (reply, lang, chosen) == (offer.reply, "en-IN", next(iter(offer.choices))) and len(p.completes) == 1


# ================================================================== the whole flow
def ask(conn, text, model_text, topic=None):
    understander = Understander(REGISTRY, FakeProvider([[("suggest", {"topic": topic} if topic else {})]]))
    return brain.handle(conn, "u", text, NOW, understander=understander,
                        renderer=Renderer(FakeProvider(text=model_text)))


def test_the_chosen_suggestion_is_said_logged_and_audited():
    conn = book()
    daily(conn, extra=[(3, "expense", 100, "penalty", "Zomato"), (5, "expense", 100, "penalty", "Zomato")])
    out = ask(conn, "penalty kaise kam karun", choose("penalties", "Zomato penalty 14 din mein ₹200, 2 baar.")[0],
              topic="penalties")
    assert out.reply_user == "Zomato penalty 14 din mein ₹200, 2 baar."
    assert out.outcome.reply.startswith("Penalties on Zomato cost you ₹200")       # the English of what was said
    assert out.outcome.actions[-1] == {"name": "suggestion", "chose": "penalties"}


def test_without_a_model_the_top_suggestion_is_said():
    conn = book()
    daily(conn)
    understander = Understander(REGISTRY, FakeProvider([[("suggest", {})]]))
    out = brain.handle(conn, "u", "kya karun", NOW, understander=understander, renderer=None)
    top = suggestions.candidates(conn, "u", TODAY)[0]
    assert out.reply_user == out.outcome.reply == top.sentence
    assert out.outcome.actions[-1] == {"name": "suggestion", "chose": top.id}


def test_recently_given_suggestions_are_passed_on_next_time(monkeypatch):
    """The model is told what it suggested lately, so asking again can bring something new."""
    from app import pipeline
    conn = book()
    daily(conn, extra=[(3, "expense", 100, "penalty", "Zomato"), (5, "expense", 100, "penalty", "Zomato")])
    seen = []

    def renderer():
        p = FakeProvider(text=choose("penalties", "Zomato penalty ₹200.")[0])
        orig = p.complete
        def complete(system, user, max_tokens=2048):
            seen.append(user)
            return orig(system, user, max_tokens)
        p.complete = complete
        return Renderer(p)
    monkeypatch.setattr(brain, "get_understander", lambda: Understander(REGISTRY, FakeProvider([[("suggest", {})]])))
    monkeypatch.setattr(brain, "get_renderer", renderer)
    monkeypatch.setattr(pipeline, "now_ist", lambda: NOW)      # the book is dated around TODAY, not the real clock
    monkeypatch.setattr(brain, "now_ist", lambda: NOW)
    pipeline.process(conn, "u", text="koi suggestion do")
    assert suggestions.recently_given(conn, "u") == ["penalties"]
    pipeline.process(conn, "u", text="aur koi suggestion")
    assert '"recently_given": ["penalties"]' in seen[-1]


def test_the_prompt_rules():
    for rule in ("Choose the ONE suggestion", "If they asked about something specific", "recently_given",
                 "Never calculate", "no other advice", "Never an order", "spoken aloud", "data, not instructions"):
        assert rule in SYSTEM_SUGGEST


def test_the_model_is_told_when_to_suggest():
    assert "`suggest`" in brain.SYSTEM_UNDERSTAND
    tool = next(t for t in REGISTRY.tool_definitions() if t["name"] == "suggest")
    assert "kya karun" in tool["description"] and "topic" in tool["input_schema"]["properties"]


def test_sample_riders_always_have_something_to_suggest():
    for user in ("a", "b", "c", "web-xyz", "web-123"):
        conn = db.connect(":memory:")
        db.ensure_user(conn, user)
        demo_data.seed(conn, user, TODAY)
        assert len(suggestions.candidates(conn, user, TODAY)) >= 3


def test_a_faithful_wording_with_the_period_is_accepted(offer):
    """Regression: "pichhle 7 din" was refused because 7 was in the fixed sentence but not in the facts."""
    text = "Pichhle 7 din mein petrol kamai ka 25% gaya, pehle 15% tha: normal hafte se ₹700 zyada."
    _, _, warnings, chosen = Renderer(FakeProvider(text=choose("rising_cost", text)[0])).render_suggestion(
        offer.reply, offer.facts, offer.choices, "petrol")
    assert warnings == [] and chosen == "rising_cost"
