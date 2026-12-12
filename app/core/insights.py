"""One insight with every save: the most useful thing to hear right after logging money.

A voice reply has room for one fact, so this picks exactly one line, by a fixed priority, and code computes
every figure in it. The model never chooses or states an insight; it only rewords the sentence afterwards.

Most riders hear "₹1,650 today" and take it as what they earned, though fuel and other costs often eat a
large share (a Bengaluru diary study found running costs of ₹18,470 on ₹35,075 gross a month). So once today
has any costs, a save of income opens with what is left after them - "asli kamai" - and then the target.

Priority, for a save that includes today's income:
  1. the daily target was just reached (plus the streak, when there is one)
  2. the target was already reached: how far above it today is
  3. the target is not reached yet: how much is left
  4. no target: today is above the rider's usual working day (never said when below - the day is not over)
For a save of expenses only:
  5. that kind of expense this week, and its share of the week's earnings
Otherwise (or when nothing above applies):
  6. the profit of the day the entries were for
"""
from datetime import date, timedelta

from . import dates, tools
from .replies import fmt_money


_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _day_name(day: date, today: date) -> str:
    if day == today:
        return "Today"
    if day == today - timedelta(days=1):
        return "Yesterday"
    return f"On {day.day} {_MONTHS[day.month - 1]}"          # "20 Nov", easy to say aloud


def _profit_line(day: date, today: date, profit: float) -> str:
    """"Today's profit is ₹480." or "Today you spent ₹300 more than you earned: a loss." Never a negative amount."""
    name = _day_name(day, today)
    if round(profit, 2) >= 0:
        if name in ("Today", "Yesterday"):
            return f"{name}'s profit is {fmt_money(profit)}."
        return f"Profit {name[0].lower()}{name[1:]} is {fmt_money(profit)}."        # "Profit on 20 Nov is ₹700."
    return f"{name} you spent {fmt_money(-profit)} more than you earned: a loss."


def _after_costs(income: float, spent: float) -> str:
    net = income - spent
    left = (f"{fmt_money(net)} after costs" if net >= 0
            else f"{fmt_money(-net)} more spent than earned")
    return f"Today {fmt_money(income)} in, {fmt_money(spent)} spent: {left}."


def _with_costs(conn, user_id: str, today: date, income: float, spent: float, income_before: float) -> str:
    """The real-earnings line, plus the target in as few amounts as possible (a reply is heard, not read)."""
    text = _after_costs(income, spent)
    target = tools.get_target(conn, user_id, today)
    if target is None:
        return text
    if income >= target > income_before:
        streak = tools.target_streak(conn, user_id, today)
        return text + f" You reached your {fmt_money(target)} target!" + (f" {streak} days in a row." if streak >= 2 else "")
    if income >= target:
        return text + f" {fmt_money(income - target)} above your target."
    return text + f" {fmt_money(target - income)} to your target."


def _income_insight(conn, user_id: str, today: date, income_before: float) -> str | None:
    s = tools.get_summary(conn, user_id, today, today)
    income = s["income"]
    if s["expense"] > 0:
        return _with_costs(conn, user_id, today, income, s["expense"], income_before)
    target = tools.get_target(conn, user_id, today)
    if target is not None:
        if income >= target > income_before:
            text = f"You reached your daily target of {fmt_money(target)}!"
            streak = tools.target_streak(conn, user_id, today)
            return text + (f" {streak} days in a row." if streak >= 2 else "")
        if income >= target:
            return f"Today {fmt_money(income)} so far, {fmt_money(income - target)} above your target."
        return f"Today {fmt_money(income)} so far. {fmt_money(target - income)} more to reach your {fmt_money(target)} target."
    average, worked = tools.recent_daily_income(conn, user_id, today)
    if worked >= 3 and income - average >= 1:
        return f"Today {fmt_money(income)} so far, {fmt_money(income - average)} more than your usual day."
    return None


def _expense_insight(conn, user_id: str, today: date, category: str) -> str | None:
    s = tools.get_summary(conn, user_id, dates.week_start(today), today)
    spent = s["expense_by_category"].get(category, 0.0)
    if spent <= 0:
        return None
    what = "Expenses" if category == "other" else category[0].upper() + category[1:]
    text = f"{what} this week: {fmt_money(spent)}"
    if s["income"] > 0:
        share = round(100 * spent / s["income"])
        if share >= 1:
            return text + f", {share}% of what you earned."
    return text + "."


def after_save(conn, user_id: str, today: date, entries: list[dict], income_before: float) -> str:
    """The one line that follows "Saved." `income_before` is today's income before these entries."""
    today_iso = today.isoformat()
    todays = [e for e in entries if e["date"] == today_iso]
    if any(e["type"] == "income" for e in todays):
        line = _income_insight(conn, user_id, today, income_before)
        if line:
            return line
    elif todays and all(e["type"] == "expense" for e in todays):
        # the biggest expense just logged speaks for the rest
        biggest = max(todays, key=lambda e: e["amount"])
        line = _expense_insight(conn, user_id, today, biggest["category"] or "other")
        if line:
            return line
    day = date.fromisoformat(entries[0]["date"]) if len({e["date"] for e in entries}) == 1 else today
    s = tools.get_summary(conn, user_id, day, day)
    if s["income"] <= 0 < s["expense"]:     # only costs that day: no "loss" before anything was earned
        name = _day_name(day, today)
        return f"{name}'s costs: {fmt_money(s['expense'])}." if name in ("Today", "Yesterday") else (
            f"Costs {name[0].lower()}{name[1:]}: {fmt_money(s['expense'])}.")
    return _profit_line(day, today, s["profit"])


# ------------------------------------------------------------------ facts for the model to choose from
def _rupees(x: float):
    """Whole rupees as an int when exact, so the model sees 1390 rather than 1390.0."""
    x = round(float(x), 2)
    return int(x) if x == int(x) else x


def facts_after_save(conn, user_id: str, today: date, entries: list[dict], income_before: float) -> dict:
    """Everything worth saying after a save, as named facts, each computed here. The model picks one or two and
    words them; it may not use a number that is not in here. A fact that would mislead is left out rather than
    flagged: there is no "below your usual day" (the day is not over) and no share of zero earnings."""
    from .replies import describe_entry
    today_iso = today.isoformat()
    facts: dict = {"saved": "; ".join(describe_entry(e, today) for e in entries)}

    if not any(e["date"] == today_iso for e in entries):
        day = date.fromisoformat(entries[0]["date"]) if len({e["date"] for e in entries}) == 1 else None
        if day:
            s = tools.get_summary(conn, user_id, day, day)
            facts["entries_were_for"] = ("yesterday" if day == today - timedelta(days=1)
                                         else f"{day.day} {_MONTHS[day.month - 1]}")
            facts.update({"that_day_income": _rupees(s["income"]), "that_day_costs": _rupees(s["expense"])})
            if s["profit"] >= 0:
                facts["that_day_after_costs"] = _rupees(s["profit"])
            elif s["income"] > 0:                      # a loss is a positive amount with its own name, never "-300"
                facts["that_day_spent_more_than_earned_by"] = _rupees(-s["profit"])
        return facts

    s = tools.get_summary(conn, user_id, today, today)
    facts["today_income"] = _rupees(s["income"])
    if s["expense"] > 0:
        facts["today_costs"] = _rupees(s["expense"])
        if s["profit"] >= 0:
            facts["today_after_costs"] = _rupees(s["profit"])
        elif s["income"] > 0:      # with nothing earned yet, "a loss" misleads: the costs alone are the fact
            facts["today_spent_more_than_earned_by"] = _rupees(-s["profit"])

    target = tools.get_target(conn, user_id, today)
    if target is not None:
        facts["daily_target"] = _rupees(target)
        if s["income"] >= target:
            facts["target_reached_just_now" if income_before < target else "target_reached_earlier_today"] = True
            if s["income"] > target:
                facts["above_target_by"] = _rupees(s["income"] - target)
            streak = tools.target_streak(conn, user_id, today)
            if streak >= 2:
                facts["target_met_days_in_a_row"] = streak
        else:
            facts["short_of_target_by"] = _rupees(target - s["income"])

    average, worked = tools.recent_daily_income(conn, user_id, today)
    if worked >= 3:
        facts["usual_working_day_income"] = _rupees(round(average))
        if s["income"] - average >= 1:
            facts["today_above_usual_day_by"] = _rupees(round(s["income"] - average))

    week = tools.get_summary(conn, user_id, dates.week_start(today), today)
    if week["income"] > 0:
        facts["this_week_income"] = _rupees(week["income"])
        if week["expense_by_category"]:
            cat, spent = next(iter(week["expense_by_category"].items()))
            facts["biggest_cost_this_week"] = cat
            facts["biggest_cost_this_week_amount"] = _rupees(spent)
            share = round(100 * spent / week["income"])
            if share >= 1:
                facts["biggest_cost_share_of_week_income_percent"] = share
            last_start = dates.week_start(today) - timedelta(days=7)
            last = tools.get_summary(conn, user_id, last_start, last_start + timedelta(days=6))
            if last["income"] > 0 and last["expense_by_category"].get(cat):
                facts["same_cost_share_last_week_percent"] = round(100 * last["expense_by_category"][cat] / last["income"])
        if len(week["income_by_platform"]) >= 2:
            name, amount = next(iter(week["income_by_platform"].items()))
            facts["best_platform_this_week"] = name
            facts["best_platform_this_week_income"] = _rupees(amount)
    facts.update(_place_facts(conn, user_id, today))
    return facts


def _place_facts(conn, user_id: str, today: date) -> dict:
    """Where and in which shift this was logged (from the app), what today has brought in this shift, and the
    rider's best shift and area over the last 30 days, compared per day worked there (see analysis.py)."""
    from . import analysis
    last = conn.execute("SELECT area, shift FROM transactions WHERE user_id = ? AND occurred_on = ? "
                        "ORDER BY id DESC LIMIT 1", (user_id, today.isoformat())).fetchone()
    if last is None or last["shift"] is None:
        return {}
    out: dict = {"logged_in_shift": last["shift"]}
    if last["area"]:
        out["logged_in_area"] = last["area"]
    got = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM transactions WHERE user_id = ? AND occurred_on = ? "
                       "AND type = 'income' AND shift = ?", (user_id, today.isoformat(), last["shift"])).fetchone()[0]
    if got > 0:
        out["today_income_this_shift"] = _rupees(got)
    start = today - timedelta(days=30)
    for group, now_in in (("shift", last["shift"]), ("area", last["area"])):
        rows = analysis.analyze(conn, user_id, group, "income", start, today, today=today)["rows"]
        if len(rows) >= analysis.MIN_GROUPS and rows[0]["value"] > rows[-1]["value"]:
            out[f"best_{group}_last_30_days"] = rows[0]["name"]
            out[f"best_{group}_income_per_day"] = rows[0]["value"]
            if now_in == rows[0]["name"]:
                out[f"now_in_best_{group}"] = True
    return out
