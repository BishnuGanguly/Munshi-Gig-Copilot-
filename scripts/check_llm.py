"""Smoke-test the model with eleven real calls: does it pick the right action with
the right arguments, can it reword a reply without changing a number, after a save does it choose an
insight from our computed facts without inventing a number, does it pick `analyze` for a question about a
pattern, and does it explain that analysis using only computed numbers? Then suggestions: does it pick
`suggest` for "kya karun", and from the suggestions found does it choose the one the rider asked about?
Then the free conversation: does "फिर से बोलो" go to `help` and get the last question repeated, and is
"petrol ka rate kya hai" answered without an invented price?

    uv run python scripts/check_llm.py                    # the provider named in BRAIN
    uv run python scripts/check_llm.py --provider sarvam  # even when BRAIN is not set

This is the first thing to run once you have a key. It exists because the provider code is tested against
mocked servers only: the endpoint, the auth header and the shape of a tool call were taken from docs seen
through search results, never exercised. A failure here names which of those is wrong.
"""
import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import get_settings  # noqa: E402  (loads .env)
from app.core import brain  # noqa: E402
from app.core.actions import REGISTRY  # noqa: E402
from app.errors import LlmUnavailableError  # noqa: E402
from app.llm import KNOWN, build_provider  # noqa: E402
import os  # noqa: E402


def check(provider) -> bool:
    ok = True
    print(f"\n== {provider.name}  (model: {getattr(provider, 'model', '?')}) ==")

    message = "aaj Swiggy se 1400 aaye aur petrol 250 ka dala"
    t = time.perf_counter()
    try:
        calls = provider.choose_actions(brain.SYSTEM_UNDERSTAND % 3, REGISTRY.tool_definitions(),
                                        f"Today is 2026-11-25.\n\nThe rider says: {brain.preprocess(message)}")
    except LlmUnavailableError as exc:
        print(f"  [FAIL] choose_actions: {exc}")
        return False
    ms = int((time.perf_counter() - t) * 1000)
    print(f"  choose_actions -> {[(c.name, c.args) for c in calls]}  ({ms} ms)")
    good = [c for c in calls if c.name == "log_entries"]
    amounts = sorted(e.get("amount") for c in good for e in c.args.get("entries", []) if isinstance(e, dict))
    if amounts == [250, 1400] and not brain.ungrounded_numbers(good[0].args, brain.preprocess(message)):
        print("  [ ok ] picked log_entries with both amounts, and every number is grounded")
    else:
        print("  [FAIL] expected one log_entries call with amounts 250 and 1400")
        ok = False
    if len(calls) > 1:
        print(f"  [note] {len(calls)} calls came back; the app reads at most {brain.MAX_ACTIONS}")

    english = "Please confirm: income ₹1,400 from Swiggy; expense ₹250 on fuel. Is that correct?"
    renderer = brain.Renderer(provider)
    t = time.perf_counter()
    reply, language, warnings = renderer.render(english, message)
    ms = int((time.perf_counter() - t) * 1000)
    print(f"  render -> [{language}] {reply}  ({ms} ms)")
    if warnings:
        print(f"  [FAIL] render fell back to English: {warnings}")
        print(f"         why  : {renderer.last_problem}")
        print(f"         model said: {renderer.last_raw[:600]!r}")
        print(f"         finish_reason={getattr(provider, 'last_finish', None)} usage={getattr(provider, 'last_usage', {})}")
        raw = getattr(provider, "last_response", None)
        if raw:
            print("         the provider's whole reply:")
            print("         " + json.dumps(raw, ensure_ascii=False)[:1800])
        ok = False
    elif reply.strip() == english.strip():
        print("  [FAIL] the reply came back word for word in English: the rider wrote Hinglish, so a label of "
              f"{language!r} on unchanged English is not a rewording")
        ok = False
    elif language not in ("hi-Latn", "hi-IN"):
        print(f"  [warn] expected Hinglish for a Hinglish message, got {language!r}")
    else:
        print("  [ ok ] reworded in the rider's language, numbers intact")

    # After a save: the model chooses the insight from facts we computed.
    facts = {"saved": "income ₹350", "today_income": 1650, "today_costs": 260, "today_after_costs": 1390,
             "daily_target": 1500, "target_reached_just_now": True, "above_target_by": 150,
             "this_week_income": 6200, "biggest_cost_this_week": "fuel", "biggest_cost_this_week_amount": 980,
             "biggest_cost_share_of_week_income_percent": 16}
    fixed = "Saved. Today ₹1,650 in, ₹260 spent: ₹1,390 after costs. You reached your ₹1,500 target!"
    renderer = brain.Renderer(provider)
    t = time.perf_counter()
    reply, language, warnings = renderer.render_insight(fixed, facts, "aur 350 mile")
    ms = int((time.perf_counter() - t) * 1000)
    print(f"  insight -> [{language}] {reply}  ({ms} ms)  facts used: {renderer.last_used}")
    if warnings:
        print(f"  [FAIL] the model's insight was not used: {warnings}")
        print(f"         model said: {renderer.last_raw[:600]!r}")
        ok = False
    elif language not in ("hi-Latn", "hi-IN"):
        print(f"  [warn] expected Hinglish for a Hinglish message, got {language!r}")
    else:
        print("  [ ok ] chose an insight from the facts, every number is one of them")

    # A question about a pattern: the model should choose `analyze`, then explain the computed table.
    question = "kaunsa din sabse accha jaata hai"
    t = time.perf_counter()
    try:
        calls = provider.choose_actions(brain.SYSTEM_UNDERSTAND % 3, REGISTRY.tool_definitions(),
                                        f"Today is 2026-11-28.\n\nThe rider says: {question}")
    except LlmUnavailableError as exc:
        print(f"  [FAIL] choose_actions for a pattern question: {exc}")
        return False
    ms = int((time.perf_counter() - t) * 1000)
    print(f"  pattern question -> {[(c.name, c.args) for c in calls]}  ({ms} ms)")
    if calls and calls[0].name == "analyze" and calls[0].args.get("group_by") == "weekday":
        print("  [ ok ] picked analyze by weekday")
    else:
        print("  [FAIL] expected analyze with group_by weekday")
        ok = False

    facts = {"period": "in the last 30 days", "grouped_by": "weekday",
             "measure": "income per working day, on average",
             "rows": [{"name": "Saturday", "value": 1900, "days": 4}, {"name": "Wednesday", "value": 1200, "days": 4},
                      {"name": "Monday", "value": 800, "days": 4}],
             "highest": "Saturday", "highest_value": 1900, "lowest": "Monday", "lowest_value": 800,
             "highest_minus_lowest": 1100}
    fixed = ("In the last 30 days, by weekday: highest Saturday, ₹1,900 earned a working day on average. "
             "Lowest Monday, ₹800.")
    renderer = brain.Renderer(provider)
    t = time.perf_counter()
    reply, language, warnings = renderer.render_insight(fixed, facts, question, brain.SYSTEM_EXPLAIN)
    ms = int((time.perf_counter() - t) * 1000)
    print(f"  explain -> [{language}] {reply}  ({ms} ms)  facts used: {renderer.last_used}")
    if warnings:
        print(f"  [FAIL] the model's explanation was not used: {warnings}")
        print(f"         model said: {renderer.last_raw[:600]!r}")
        ok = False
    else:
        print("  [ ok ] explained the analysis, every number is one of the computed facts")

    # A request for advice: the model should choose `suggest`, then pick the suggestion that fits the question.
    question = "petrol bahut lag raha hai, kya karun"
    t = time.perf_counter()
    try:
        calls = provider.choose_actions(brain.SYSTEM_UNDERSTAND % 3, REGISTRY.tool_definitions(),
                                        f"Today is 2026-11-30.\n\nThe rider says: {question}")
    except LlmUnavailableError as exc:
        print(f"  [FAIL] choose_actions for a request for advice: {exc}")
        return False
    ms = int((time.perf_counter() - t) * 1000)
    print(f"  advice request -> {[(c.name, c.args) for c in calls]}  ({ms} ms)")
    if calls and calls[0].name == "suggest":
        print("  [ ok ] picked suggest")
    else:
        print("  [FAIL] expected suggest")
        ok = False

    found = [
        {"id": "platform_per_day", "topic": "platform", "about": "one app earning clearly more per working day",
         "amount_at_stake_per_week": 1400, "facts": {"best_platform": "Swiggy", "best_platform_per_working_day": 1010,
         "other_platform": "Zomato", "other_platform_per_working_day": 544, "difference_per_day": 466}},
        {"id": "rest_day", "topic": "rest", "about": "the weekday that costs least to take off",
         "amount_at_stake_per_week": 1060, "facts": {"cheapest_day_to_rest": "Monday", "that_day_average_income": 1070,
         "best_day": "Sunday", "best_day_average_income": 2132, "difference_per_day": 1062}},
        {"id": "rising_cost", "topic": "costs", "about": "fuel taking a bigger share of earnings",
         "amount_at_stake_per_week": 320, "facts": {"cost": "fuel", "spent_last_7_days": 1640,
         "share_of_earnings_last_7_days_percent": 18, "share_of_earnings_before_percent": 15,
         "more_than_a_usual_week": 320, "based_on": "the last 7 days against the 21 days before"}},
    ]
    facts = {"rider_asked_about": "costs", "recently_given": [], "suggestions": found}
    choices = {"rising_cost": "Fuel took 18% of your earnings in the last 7 days, up from 15% before: ₹320 more "
                              "than a usual week. Worth a look.",
               "platform_per_day": "x", "rest_day": "x"}
    renderer = brain.Renderer(provider)
    t = time.perf_counter()
    reply, language, warnings, chosen = renderer.render_suggestion(choices["rising_cost"], facts, choices, question)
    ms = int((time.perf_counter() - t) * 1000)
    print(f"  suggestion -> chose {chosen}: [{language}] {reply}  ({ms} ms)")
    if warnings:
        print(f"  [FAIL] the model's suggestion was not used: {warnings}")
        print(f"         model said: {renderer.last_raw[:600]!r}")
        ok = False
    elif chosen != "rising_cost":
        print(f"  [FAIL] the rider asked about petrol, but the model chose {chosen!r} over the fuel suggestion")
        ok = False
    else:
        print("  [ ok ] chose the suggestion about what was asked, every number is one of its facts")

    # Free conversation: the model answers by itself from the context, with the one number check.
    from datetime import datetime as _dt
    from app.core import conversation, db as _db, dates as _dates
    from app.core.registry import Context
    conn = _db.connect(":memory:")
    _db.ensure_user(conn, "check")
    asked = "Swiggy se ₹1,400 income aur petrol ₹250 kharcha. Sahi hai?"
    _db.log_message(conn, "check", transcript="aaj swiggy se 1400 aaye aur petrol 250 ka dala",
                    reply_user_language=asked, reply_english="Please confirm: income ₹1,400 from Swiggy; expense ₹250 on fuel. Is that correct?")
    ctx = Context(conn, "check", _dt(2026, 11, 30, 18, 0, tzinfo=_dates.IST))
    for message, want in (("फिर से बोलो", "repeat"), ("petrol ka rate kya hai aaj", "no price")):
        t = time.perf_counter()
        try:
            calls = provider.choose_actions(brain.SYSTEM_UNDERSTAND % 3, REGISTRY.tool_definitions(),
                                            f"Today is 2026-11-30.\n\nThe rider says: {message}")
        except LlmUnavailableError as exc:
            print(f"  [FAIL] choose_actions for {message!r}: {exc}")
            return False
        print(f"  {message!r} -> {[(c.name, c.args) for c in calls]}  ({int((time.perf_counter() - t) * 1000)} ms)")
        if not calls or calls[0].name != "help":
            print("  [FAIL] expected help (the assistant answers it itself)")
            ok = False
        renderer = brain.Renderer(provider)
        t = time.perf_counter()
        reply, language, warnings = renderer.render_insight(
            "I can log your earnings and expenses.", conversation.context(ctx), message,
            brain.SYSTEM_CONVERSE, max_chars=brain.MAX_CONVERSE_CHARS)
        print(f"  answer -> [{language}] {reply}  ({int((time.perf_counter() - t) * 1000)} ms)")
        if warnings:
            print(f"  [FAIL] the answer was not used: {warnings}")
            print(f"         model said: {renderer.last_raw[:600]!r}")
            ok = False
        elif want == "repeat" and not ("1,400" in reply or "1400" in reply or "१,४००" in reply):
            print("  [FAIL] asked to repeat, but the last question (₹1,400 and ₹250) was not said again")
            ok = False
        else:
            print(f"  [ ok ] {'repeated the last question' if want == 'repeat' else 'answered without an invented number'}")
    return ok


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--provider", help=f"one of: {', '.join(KNOWN)} (default: whatever BRAIN names)")
    args = ap.parse_args()
    get_settings()
    name = args.provider or os.getenv("BRAIN", "none").strip().lower()
    if name in ("", "none"):
        print("BRAIN is not set. Set BRAIN=sarvam in .env, or pass --provider sarvam.")
        return 2
    results = {name: check(build_provider(name))}
    print("\n" + "\n".join(f"{'PASS' if v else 'FAIL'}  {k}" for k, v in results.items()))
    return 0 if all(results.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
