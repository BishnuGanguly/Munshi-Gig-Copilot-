"""Suggestions: code finds what is worth suggesting, the model picks which one to give.

Code decides the CATEGORIES and does all the arithmetic. For each category it checks there is enough data, then
computes the facts and a plain English sentence; a category with nothing worth saying is left out. The model
receives every candidate and chooses the one that fits the rider best - what they asked about, or else what is
worth most - and words it in their language (app/core/brain.py, SYSTEM_SUGGEST). Every number it says must be one
of the chosen candidate's facts, or the fixed sentence of the top candidate is said instead.

Categories (topic: what the rider might ask about):
  rest_day           rest       the weekday that costs least to take off
  rising_cost        costs      a cost taking a bigger share of earnings than it used to
  target_fit         target     a target that is rarely reached, or always beaten easily
  platform_per_day   platform   one app earning clearly more per working day, after its own costs
  penalties          penalties  platform penalties adding up

A suggestion is an observation plus an option ("if you ..."), never an order, from the rider's own data only.
"""
from dataclasses import dataclass, field
from datetime import date, timedelta

from . import analysis, tools
from .replies import fmt_money

TOPICS = ["any", "rest", "costs", "target", "platform", "penalties"]


@dataclass
class Candidate:
    id: str
    topic: str
    about: str                   # one line, for the model: what this suggestion is about
    facts: dict
    sentence: str                # the fixed English sentence: no model, or the model's answer was unusable
    at_stake: int                # rupees a week this is about, roughly: ranks the candidates without a model
    def for_model(self) -> dict:
        return {"id": self.id, "topic": self.topic, "about": self.about, "amount_at_stake_per_week": self.at_stake,
                "facts": self.facts}


def _w(x) -> int:
    return int(round(float(x)))


def rest_day(conn, user_id, today) -> Candidate | None:
    start = today - timedelta(days=29)
    rows = analysis.analyze(conn, user_id, "weekday", "income", start, today, today=today)["rows"]
    rows = [r for r in rows if r["days"] >= 2]
    if len(rows) < 3:
        return None
    best, low = rows[0], rows[-1]
    if low["value"] > best["value"] * 0.75:          # no weekday clearly cheaper to skip
        return None
    gap = best["value"] - low["value"]
    return Candidate(
        "rest_day", "rest", "the weekday that costs the rider least to take off, from average income per working day",
        {"cheapest_day_to_rest": low["name"], "that_day_average_income": low["value"],
         "best_day": best["name"], "best_day_average_income": best["value"], "difference_per_day": gap,
         "based_on": "the last 30 days"},
        f"If you take a day off, {low['name']} costs you least: {fmt_money(low['value'])} on average a working day, "
        f"against {fmt_money(best['value'])} on {best['name']}.",
        gap)


def rising_cost(conn, user_id, today) -> Candidate | None:
    """The last 7 days against the 21 before them (rolling, so it works on a Monday too)."""
    recent = tools.get_summary(conn, user_id, today - timedelta(days=7), today - timedelta(days=1))
    before = tools.get_summary(conn, user_id, today - timedelta(days=28), today - timedelta(days=8))
    if recent["income"] <= 0 or before["income"] <= 0:
        return None
    best = None
    for cat, spent in recent["expense_by_category"].items():
        if cat in ("emi", "rent"):                     # fixed dues, not something that creeps
            continue
        if not before["expense_by_category"].get(cat):  # new this week: a one-off (a repair), not a rising cost
            continue
        share_now = 100 * spent / recent["income"]
        share_before = 100 * before["expense_by_category"][cat] / before["income"]
        usual_week = before["expense_by_category"].get(cat, 0) / 3
        extra = spent - usual_week
        if share_now - share_before >= 3 and extra >= 150 and (best is None or extra > best[3]):
            best = (cat, share_now, share_before, extra, spent)
    if not best:
        return None
    cat, now, then, extra, spent = best
    return Candidate(
        "rising_cost", "costs", f"{cat} taking a bigger share of earnings in the last 7 days than before",
        {"cost": cat, "spent_last_7_days": _w(spent), "share_of_earnings_last_7_days_percent": _w(now),
         "share_of_earnings_before_percent": _w(then), "more_than_a_usual_week": _w(extra),
         "based_on": "the last 7 days against the 21 days before"},
        f"{cat[0].upper()}{cat[1:]} took {_w(now)}% of your earnings in the last 7 days, up from {_w(then)}% before: "
        f"{fmt_money(_w(extra))} more than a usual week. Worth a look.",
        _w(extra))


def target_fit(conn, user_id, today) -> Candidate | None:
    target = tools.get_target(conn, user_id, today)
    if target is None:
        return None
    met = worked = 0
    for n in range(1, 8):
        p = tools.target_progress(conn, user_id, today - timedelta(days=n))
        if p and p["income"] > 0:
            worked += 1
            met += p["met"]
    average, days = tools.recent_daily_income(conn, user_id, today)
    if worked < 4 or days < 4:
        return None
    usual, t = _w(average), _w(target)
    if met * 2 < worked and usual < target:
        return Candidate(
            "target_fit", "target", "a daily target the rider rarely reaches",
            {"daily_target": t, "days_reached": met, "working_days": worked, "usual_working_day_income": usual,
             "target_minus_usual_day": t - usual},
            f"You reached your {fmt_money(t)} target on {met} of your last {worked} working days. Your usual day is "
            f"{fmt_money(usual)}; a target near that may be easier to keep.",
            (t - usual) * 2)
    if met == worked and usual >= target * 1.2:
        return Candidate(
            "target_fit", "target", "a daily target the rider beats every day",
            {"daily_target": t, "days_reached": met, "working_days": worked, "usual_working_day_income": usual,
             "usual_day_minus_target": usual - t},
            f"You beat your {fmt_money(t)} target on all of your last {worked} working days; your usual day is "
            f"{fmt_money(usual)}. A higher target could push you further.",
            (usual - t) * 2)
    return None


def platform_per_day(conn, user_id, today) -> Candidate | None:
    b = tools.platform_breakdown(conn, user_id, today - timedelta(days=29), today)["platforms"]
    per_day = sorted(((name, _w(p["net"] / p["days"]), p["days"]) for name, p in b.items() if p["days"] >= 3),
                     key=lambda x: -x[1])
    if len(per_day) < 2:
        return None
    (best, a, _), (other, c, _) = per_day[0], per_day[-1]
    if a <= 0 or (c > 0 and a < c * 1.2):            # no app pays after its own costs: nothing to suggest
        return None
    facts = {"best_platform": best, "best_platform_per_working_day": a, "other_platform": other,
             "difference_per_day": a - c, "based_on": "the last 30 days"}
    if c >= 0:
        facts["other_platform_per_working_day"] = c
        other_says = f"{other} {fmt_money(c)}"
    else:                          # its own costs (penalties) are more than it pays: a loss, never "-₹50"
        facts["other_platform_loss_per_working_day"] = -c
        other_says = f"{other} loses you {fmt_money(-c)}"
    return Candidate(
        "platform_per_day", "platform", "one app earning clearly more per working day, after its own costs", facts,
        f"{best} earns you {fmt_money(a)} a working day after its own costs, {other_says}. "
        f"If you can choose your hours, {best} pays more.",
        (a - c) * 3)


def penalties(conn, user_id, today) -> Candidate | None:
    rows = conn.execute(
        "SELECT platform, SUM(amount) AS total, COUNT(*) AS n FROM transactions WHERE user_id = ? AND type = 'expense' "
        "AND category = 'penalty' AND platform IS NOT NULL AND occurred_on >= ? AND occurred_on < ? "
        "GROUP BY platform ORDER BY total DESC", (user_id, (today - timedelta(days=14)).isoformat(), today.isoformat())).fetchall()
    if not rows or rows[0]["total"] < 100:
        return None
    r = rows[0]
    times = "once" if r["n"] == 1 else f"{r['n']} times"
    return Candidate(
        "penalties", "penalties", f"penalties from {r['platform']} adding up",
        {"platform": r["platform"], "penalties_last_14_days": _w(r["total"]), "times": r["n"],
         "based_on": "the last 14 days"},
        f"Penalties on {r['platform']} cost you {fmt_money(_w(r['total']))} in the last 14 days ({times}). "
        "Avoiding them keeps that money.",
        _w(r["total"] / 2))


FINDERS = [rest_day, rising_cost, target_fit, platform_per_day, penalties]


def candidates(conn, user_id: str, today: date) -> list[Candidate]:
    """Every suggestion worth making now, most money at stake first."""
    found = [c for c in (f(conn, user_id, today) for f in FINDERS) if c]
    return sorted(found, key=lambda c: -c.at_stake)


def recently_given(conn, user_id: str, limit: int = 30) -> list[str]:
    """Ids of suggestions given in the rider's recent messages, newest first (so the model can vary them)."""
    import json
    out = []
    for (raw,) in conn.execute("SELECT actions_json FROM messages WHERE user_id = ? AND actions_json LIKE ? "
                               "ORDER BY id DESC LIMIT ?", (user_id, '%"suggestion"%', limit)):
        try:
            for a in json.loads(raw or "[]"):
                if a.get("name") == "suggestion" and a.get("chose") and a["chose"] not in out:
                    out.append(a["chose"])
        except (ValueError, AttributeError):
            continue
    return out
