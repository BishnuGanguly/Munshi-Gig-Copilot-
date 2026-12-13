"""Action handlers, and the registry that exposes them. Logic only; app/core/brain.py routes to them.

Every number shown to the user is computed here with tools.* (SQL/code), never by a model. `ask_data` is the
one place the model writes the SQL itself; it runs on a read-only copy of the rider's rows (data_query.py)."""
import logging
import re
from datetime import date

from . import (
    analysis,
    conversation,
    data_change,
    data_query,
    dates,
    insights,
    presence,
    replies,
    suggestions,
    tools,
    travel,
    validate,
)
from .registry import ActionSpec, Context, Outcome, Registry
from .replies import fmt_money, profit_or_loss

log = logging.getLogger("munshi.actions")

CATEGORIES = validate.ALL_CATEGORIES
PLATFORMS = validate.PLATFORMS


# ------------------------------------------------------------------ shared helpers
def entry_out(e: dict, status: str) -> dict:
    return {**e, "status": status}


def readback(entries: list[dict], today: date) -> str:
    return "Please confirm: " + "; ".join(replies.describe_entry(e, today) for e in entries) + ". Is that correct?"


def ask_type(entries: list[dict]) -> str:
    missing = [e for e in entries if e["type"] is None]
    if len(missing) == 1:
        return f"Was {fmt_money(missing[0]['amount'])} income or an expense?"
    return "Were these amounts income or expenses? Please tell me for each one."


def _complete(e: dict, today: date) -> dict:
    """Fill defaults so entries from any source have the same shape, and make the category fit the type."""
    e = dict(e)
    e.setdefault("type", None)
    e.setdefault("platform", None)
    if e["type"] is None:          # live eval: "petrol 250" sometimes came without a type and was asked about
        e["type"] = validate.type_of_category(e.get("category"))
    if not e.get("date"):
        e["date"] = today.isoformat()
    e["category"] = validate.fit_category(e["type"], e.get("category"))
    return e


def _same_entry(old: dict, new: dict) -> bool:
    """`new` restates `old`: the same amount, and a type that agrees (or answers the one that was missing)."""
    return old.get("amount") == new.get("amount") and old.get("type") in (None, new.get("type"))


def merge_waiting(waiting: list[dict], new: list[dict], replace: bool) -> list[dict]:
    """Entries the rider has not confirmed yet, plus the ones just reported.

    A rider often adds to a read-back before saying yes ("uber se 300" ... "aur chai 20"). Replacing the
    waiting entries then would silently lose the first one, so new entries are ADDED. An entry that restates
    a waiting one (the same amount, e.g. the answer to "income or expense?") takes its place. Only an explicit
    correction (`replace_waiting`) discards what was waiting."""
    if replace:
        return new
    kept = [w for w in waiting if not any(_same_entry(w, n) for n in new)]
    return kept + new


def update_readback(last: dict, fields: dict, today: date) -> str:
    new = {**last, **{("occurred_on" if k == "date" else k): v for k, v in fields.items()}}
    return (f"Change the last entry from {replies.describe_tx(last, today)} to {replies.describe_tx(new, today)}? "
            "Say yes to confirm.")


# ------------------------------------------------------------------ target sentences
def progress_sentence(p: dict) -> str:
    if p["met"]:
        return f"Today {fmt_money(p['income'])} of {fmt_money(p['target'])}. Target reached!"
    return f"Today {fmt_money(p['income'])} of {fmt_money(p['target'])}. {fmt_money(p['remaining'])} to go."


# ------------------------------------------------------------------ log_entries
def _log_run(ctx: Context, args: dict) -> Outcome:
    new = [_complete(e, ctx.today) for e in args["entries"]]
    problems = [p for e in new for p in validate.validate_entry(e, ctx.today)]
    if "amount_out_of_range" in problems:
        return Outcome(replies.BAD_AMOUNT, intent="log")
    if "bad_date" in problems:
        return Outcome(replies.BAD_DATE, intent="log")
    waiting = tools.get_pending(ctx.conn, ctx.user_id, ctx.now)
    if waiting and waiting.get("action") == "log_entries":
        entries = merge_waiting(waiting["entries"], new, bool(args.get("replace_waiting")))
    else:
        entries = new
    if "needs_type" in problems:
        tools.set_pending(ctx.conn, ctx.user_id, {"action": "log_entries", "entries": entries, "awaiting": "type"}, ctx.now)
        return Outcome(ask_type(entries), [entry_out(e, "needs_type") for e in entries], "log")
    tools.set_pending(ctx.conn, ctx.user_id, {"action": "log_entries", "entries": entries}, ctx.now)
    return Outcome(readback(entries, ctx.today), [entry_out(e, "pending_confirmation") for e in entries], "log")


def _log_commit(ctx: Context, pending: dict) -> Outcome:
    today = ctx.today
    before = tools.get_summary(ctx.conn, ctx.user_id, today, today)["income"]
    # Where and in which shift it was logged, from the app: only for today's entries. "Kal 1400 mile", said
    # today, was not earned in today's shift or wherever the rider happens to be now.
    area, shift = presence.where_and_when(ctx.conn, ctx.user_id, ctx.now)
    for e in pending["entries"]:
        now_ish = e["date"] == today.isoformat()
        tools.add_transaction(ctx.conn, ctx.user_id, e["type"], e["amount"], e["category"], e["platform"], e["date"],
                              area if now_ish else None, shift if now_ish else None)
    # The fixed sentence is what the rider hears without a model, and whenever the model's choice is unusable.
    reply = "Saved. " + insights.after_save(ctx.conn, ctx.user_id, today, pending["entries"], before)
    facts = insights.facts_after_save(ctx.conn, ctx.user_id, today, pending["entries"], before)
    return Outcome(reply, [entry_out(e, "saved") for e in pending["entries"]], "confirm", facts=facts)


# ------------------------------------------------------------------ correct_entry / delete_entry (the last SAVED entry)
def _correct_run(ctx: Context, args: dict) -> Outcome:
    last = tools.get_last_transaction(ctx.conn, ctx.user_id)
    if not last:
        return Outcome("There is no saved entry to correct.", intent="correct")
    fields = {k: args[k] for k in ("amount", "category", "platform", "type") if args.get(k) is not None}
    if not fields:
        return Outcome("What should I change? For example: it should be 300.", intent="correct")
    if "type" in fields or "category" in fields:     # an income left as "fuel" would be nonsense
        fitted = validate.fit_category(fields.get("type", last["type"]), fields.get("category", last["category"]))
        if fitted != last["category"] or "category" in fields:
            fields["category"] = fitted
    if "amount" in fields and not (validate.MIN_AMOUNT <= fields["amount"] <= validate.MAX_AMOUNT):
        return Outcome(replies.BAD_AMOUNT, intent="correct")
    tools.set_pending(ctx.conn, ctx.user_id, {"action": "correct_entry", "tx_id": last["id"], "fields": fields}, ctx.now)
    return Outcome(update_readback(last, fields, ctx.today), intent="correct")


def _correct_commit(ctx: Context, pending: dict) -> Outcome:
    ok = tools.update_transaction(ctx.conn, ctx.user_id, pending["tx_id"], **pending["fields"])
    last = tools.get_last_transaction(ctx.conn, ctx.user_id)
    if not ok or not last:
        return Outcome("I could not find that entry any more.", intent="confirm")
    return Outcome(f"Updated. The last entry is now {replies.describe_tx(last, ctx.today)}.", intent="confirm")


def _delete_run(ctx: Context, args: dict) -> Outcome:
    last = tools.get_last_transaction(ctx.conn, ctx.user_id)
    if not last:
        return Outcome(replies.NO_ENTRIES, intent="delete")
    tools.set_pending(ctx.conn, ctx.user_id, {"action": "delete_entry", "tx_id": last["id"]}, ctx.now)
    return Outcome(f"Delete the last entry ({replies.describe_tx(last, ctx.today)})? Say yes to confirm.", intent="delete")


def _delete_commit(ctx: Context, pending: dict) -> Outcome:
    ok = tools.delete_transaction(ctx.conn, ctx.user_id, pending["tx_id"])
    return Outcome("Deleted." if ok else "I could not find that entry any more.", intent="confirm")


# ------------------------------------------------------------------ change_data (several or older entries)
MAX_READBACK = 5


def _change_line(ch: dict, today: date) -> str:
    before = replies.describe_entry({**ch["before"], "date": ch["before"]["occurred_on"]}, today)
    if ch["after"] is None:
        return f"delete {before}"
    return f"{before} -> {replies.describe_entry({**ch['after'], 'date': ch['after']['occurred_on']}, today)}"


def _change_run(ctx: Context, args: dict) -> Outcome:
    """The model wrote one UPDATE or DELETE. It runs only on a copy: what it WOULD change is checked, read back,
    and kept as the pending change; the statement itself never touches the rider's book (app/core/data_change)."""
    try:
        changes = data_change.dry_run(ctx, args["sql"])
        data_change.check(changes, ctx.today)
    except data_change.ChangeError as exc:
        log.warning("change_data refused: %s | sql=%r", exc, args.get("sql", "")[:300])
        if "no entry matched" in str(exc):
            return Outcome("I found no saved entry like that, so nothing will change.", intent="change",
                           warnings=["change_matched_nothing"])
        return Outcome("I could not work out that change. Please say which entry and what it should be, like "
                       "'yesterday's Zomato 610 should be 650'.",
                       intent="change", warnings=[f"change_refused: {exc}"])
    return propose_change(ctx, changes)


def propose_change(ctx: Context, changes: list[dict]) -> Outcome:
    """Keep a checked change as pending and read it back; applied only after a yes."""
    tools.set_pending(ctx.conn, ctx.user_id, {"action": "change_data", "changes": changes}, ctx.now)
    lines = [_change_line(ch, ctx.today) for ch in changes[:MAX_READBACK]]
    more = f" and {len(changes) - MAX_READBACK} more" if len(changes) > MAX_READBACK else ""
    deleting = all(ch["after"] is None for ch in changes)
    verb = "Delete" if deleting else "Change"
    n = len(changes)
    return Outcome(f"{verb} {n} {'entry' if n == 1 else 'entries'}: {'; '.join(lines)}{more}? Say yes to confirm.",
                   intent="change")


def _change_commit(ctx: Context, pending: dict) -> Outcome:
    if not data_change.apply(ctx.conn, ctx.user_id, pending["changes"]):
        return Outcome("Those entries changed in the meantime, so I changed nothing. Please say it again.",
                       intent="confirm", warnings=["change_stale"])
    n = len(pending["changes"])
    return Outcome(f"Done. {n} {'entry' if n == 1 else 'entries'} updated.", intent="confirm")


# ------------------------------------------------------------------ query_summary
def _phrase(label: str, rest: str) -> str:
    return f"{label[0].upper()}{label[1:]} {rest}"


def _top(d: dict, n: int = 3) -> str:
    return ", ".join(f"{k} {fmt_money(v)}" for k, v in list(d.items())[:n])


def _kinds(d: dict) -> str:
    """A breakdown in brackets: just the name when there is one (the total already says the amount)."""
    return next(iter(d)) if len(d) == 1 else _top(d)


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def _income_part(s: dict) -> str:
    text = f"income {fmt_money(s['income'])}"
    return text + f" ({_top(s['income_by_platform'])})" if len(s["income_by_platform"]) >= 2 else text


def _expense_part(s: dict) -> str:
    if s["expense"] == 0:
        return "no expenses"
    text = f"expenses {fmt_money(s['expense'])}"
    return text + f" ({_top(s['expense_by_category'])})" if s["expense_by_category"] else text


def daily_summary(ctx: Context, day: date, label: str) -> str:
    """The end-of-day report: where the money came from, where it went, the profit, the target, and how the
    day compares with the rider's recent working days. Every figure comes from SQL."""
    s = tools.get_summary(ctx.conn, ctx.user_id, day, day)
    if s["count"] == 0:
        return f"No entries recorded {label}."
    parts = [_phrase(label, f": {_income_part(s)}").replace(" :", ":"),
             _expense_part(s)[0].upper() + _expense_part(s)[1:], _cap(profit_or_loss(s['profit']))]
    if s["saving"] > 0:
        parts.append(f"You also saved {fmt_money(s['saving'])}")
    p = tools.target_progress(ctx.conn, ctx.user_id, day)
    if p:
        parts.append(f"Target {fmt_money(p['target'])} reached" if p["met"]
                     else f"{fmt_money(p['remaining'])} short of your {fmt_money(p['target'])} target")
    average, worked = tools.recent_daily_income(ctx.conn, ctx.user_id, day)
    average = round(average)                      # whole rupees: "₹1,503.33" is clumsy to hear
    if worked >= 3 and s["income"] > 0:
        gap = round(s["income"] - average)
        if abs(gap) < 1:
            parts.append(f"About the same as your recent daily average of {fmt_money(average)}")
        else:
            parts.append(f"Income is {fmt_money(abs(gap))} {'above' if gap > 0 else 'below'} your recent "
                         f"daily average of {fmt_money(average)}")
    return ". ".join(parts) + "."


def _costs_part(p: dict) -> str:
    return f"costs {fmt_money(p['costs'])} ({_kinds(p['costs_by_category'])})"


def _shared_note(shared: dict) -> str:
    if shared["total"] <= 0:
        return ""
    return (f" Shared costs of {fmt_money(shared['total'])} ({_kinds(shared['by_category'])}) "
            "are not split between platforms.")


def platform_profit(ctx: Context, platform: str, label: str, start, end) -> str:
    b = tools.platform_breakdown(ctx.conn, ctx.user_id, start, end)
    p = b["platforms"].get(platform)
    if not p:
        return f"Nothing recorded for {platform} {label}."
    text = _phrase(label, f"from {platform}: earned {fmt_money(p['income'])}")
    if p["costs"] > 0:
        text += f", {_costs_part(p)}, {profit_or_loss(p['net'], 'net')}"
    return text + "." + _shared_note(b["shared"])


def platform_report(ctx: Context, label: str, start, end, period: str) -> str:
    """Every platform's own profit, side by side. Over several days each platform is also given per working
    day, which is a fairer comparison than totals: a rider may simply have spent more days on one app."""
    b = tools.platform_breakdown(ctx.conn, ctx.user_id, start, end)
    if not b["platforms"]:
        return f"No income with a platform recorded {label}."
    single_day = period in ("today", "yesterday")
    items = []
    for name, p in b["platforms"].items():
        item = f"{name} {profit_or_loss(p['net'], 'net')}"
        if p["costs"] > 0:
            item += f" (earned {fmt_money(p['income'])}, {_costs_part(p)})"
        if not single_day and p["days"] > 1:
            per_day = round(p["net"] / p["days"])
            item += (f", {fmt_money(per_day)} a day over {p['days']} days" if per_day >= 0
                     else f", a loss of {fmt_money(-per_day)} a day over {p['days']} days")
        items.append(item)
    return _phrase(label, "by platform: ") + "; ".join(items) + "." + _shared_note(b["shared"])


def answer_query(ctx: Context, q: validate.Query) -> str:
    if q.kind == "hours":
        return "I do not track working hours yet."
    label, start, end = dates.resolve_period(q.period, ctx.today)
    if q.kind == "platform_breakdown":
        return platform_report(ctx, label, start, end, q.period)
    if q.kind in ("profit", "summary") and q.platform:
        return platform_profit(ctx, q.platform, label, start, end)
    if q.kind == "summary" and q.period in ("today", "yesterday"):
        return daily_summary(ctx, start, label)
    # Every filter the rider asked for is applied; one we could not apply would give a confidently wrong total.
    s = tools.get_summary(ctx.conn, ctx.user_id, start, end, category=q.category, platform=q.platform)
    if q.kind == "earnings":
        source = f" from {q.platform}" if q.platform else ""
        what = " in incentives" if q.category == "incentive" else ""
        if s["income"] == 0:
            return f"No income{source}{what} recorded {label}."
        text = _phrase(label, f"you earned {fmt_money(s['income'])}{source}{what}")
        if len(s["income_by_platform"]) >= 2 and not q.platform:
            text += ". " + _top(s["income_by_platform"])
        return text + "."
    if q.kind == "spending":
        on = f" on {q.category}" if q.category else ""
        on += f" for {q.platform}" if q.platform else ""
        if s["expense"] == 0:
            return f"No expenses{on} recorded {label}."
        text = _phrase(label, f"you spent {fmt_money(s['expense'])}{on}")
        if not q.category and s["expense_by_category"]:
            cat, val = next(iter(s["expense_by_category"].items()))
            text += f". Biggest: {cat} {fmt_money(val)}"
        return text + "."
    if q.kind == "savings":
        return f"No savings recorded {label}." if s["saving"] == 0 else _phrase(label, f"you saved {fmt_money(s['saving'])}.")
    if s["count"] == 0:                                              # profit / summary over a longer period
        return f"No entries recorded {label}."
    head = f"{label[0].upper()}{label[1:]}"
    if q.kind == "summary":
        text = f"{head}: {_income_part(s)}. {_expense_part(s)[0].upper()}{_expense_part(s)[1:]}. {_cap(profit_or_loss(s['profit']))}."
        return text + (f" You also saved {fmt_money(s['saving'])}." if s["saving"] > 0 else "")
    return f"{head}: income {fmt_money(s['income'])}, expenses {fmt_money(s['expense'])}, {profit_or_loss(s['profit'])}."


def _query_run(ctx: Context, args: dict) -> Outcome:
    q = validate.Query(args["kind"], args.get("period") or "today", args.get("category"), args.get("platform"))
    return Outcome(answer_query(ctx, q), intent="query")


# ------------------------------------------------------------------ analyze
# A month of data is what a weekday pattern needs; "this week" would rarely have each day twice.
ANALYZE_DEFAULT_PERIOD = "last_30_days"


def _analyze_run(ctx: Context, args: dict) -> Outcome:
    group_by = args["group_by"]
    measure = args.get("measure") or ("costs" if group_by == "category" else "income")
    label, start, end = dates.resolve_period(args.get("period") or ANALYZE_DEFAULT_PERIOD, ctx.today)
    result = analysis.analyze(ctx.conn, ctx.user_id, group_by, measure, start, end, today=ctx.today)
    reply = analysis.summary_sentence(result, group_by, label)
    if len(result["rows"]) < analysis.MIN_GROUPS:
        return Outcome(reply, intent="analyze")          # nothing to explain: say so plainly
    return Outcome(reply, intent="analyze", facts=analysis.facts(result, group_by, label), facts_for="analysis")


# ------------------------------------------------------------------ suggest
NO_SUGGESTION = ("I don't have a suggestion yet: I need about a week of your entries to find one. Keep logging, "
                 "and ask me again.")


def _suggest_run(ctx: Context, args: dict) -> Outcome:
    """Code finds the candidates; the model, when there is one, picks which to give (brain.Renderer)."""
    topic = args.get("topic") or "any"
    found = suggestions.candidates(ctx.conn, ctx.user_id, ctx.today)
    if not found:
        return Outcome(NO_SUGGESTION, intent="suggest")
    on_topic = [c for c in found if c.topic == topic]
    default = (on_topic or found)[0]                  # what is said without a model: on the topic, else most at stake
    choices = {default.id: default.sentence, **{c.id: c.sentence for c in found}}
    facts = {"rider_asked_about": topic, "recently_given": suggestions.recently_given(ctx.conn, ctx.user_id)[:3],
             "suggestions": [c.for_model() for c in found]}
    return Outcome(default.sentence, intent="suggest", facts=facts, facts_for="suggestion", choices=choices)


# ------------------------------------------------------------------ set_target / get_target_progress
def _target_range_msg() -> str:
    return f"A daily target must be between {fmt_money(validate.TARGET_MIN)} and {fmt_money(validate.TARGET_MAX)}."


def _target_proposal(ctx: Context, amount: float) -> str:
    current = tools.get_target(ctx.conn, ctx.user_id, ctx.today)
    if current is None:
        return f"Set your daily income target to {fmt_money(amount)}? Say yes to confirm."
    return f"Change your daily income target from {fmt_money(current)} to {fmt_money(amount)}? Say yes to confirm."


def _set_target_run(ctx: Context, args: dict) -> Outcome:
    amount = float(args["amount"])
    if not (validate.TARGET_MIN <= amount <= validate.TARGET_MAX):
        return Outcome(_target_range_msg(), intent="target")
    if tools.get_target(ctx.conn, ctx.user_id, ctx.today) == amount:
        return Outcome(f"Your daily income target is already {fmt_money(amount)}.", intent="target")
    tools.set_pending(ctx.conn, ctx.user_id, {"action": "set_target", "amount": amount}, ctx.now)
    return Outcome(_target_proposal(ctx, amount), intent="target")


def _set_target_commit(ctx: Context, pending: dict) -> Outcome:
    tools.set_target(ctx.conn, ctx.user_id, pending["amount"], ctx.today)
    reply = f"Done. Your daily income target is {fmt_money(pending['amount'])}."
    p = tools.target_progress(ctx.conn, ctx.user_id, ctx.today)
    if p and p["income"] > 0:
        reply += " " + progress_sentence(p)
    return Outcome(reply, intent="confirm")


def _progress_run(ctx: Context, args: dict) -> Outcome:
    day = ctx.today
    if args.get("day") == "yesterday":
        day = date.fromordinal(ctx.today.toordinal() - 1)
    if tools.get_target(ctx.conn, ctx.user_id, ctx.today) is None and tools.get_target(ctx.conn, ctx.user_id, day) is None:
        return Outcome("You have not set a daily target. Say for example: set my daily target to 1500.", intent="target")
    p = tools.target_progress(ctx.conn, ctx.user_id, day)
    if p is None:
        return Outcome("No target was set for that day.", intent="target")
    if day == ctx.today:
        text = progress_sentence(p)
        streak = tools.target_streak(ctx.conn, ctx.user_id, ctx.today)
    else:
        text = f"Yesterday {fmt_money(p['income'])} of {fmt_money(p['target'])}. " + (
            "Target reached." if p["met"] else f"Missed by {fmt_money(p['remaining'])}.")
        streak = 0
    if streak >= 2:
        text += f" Streak: {streak} days."
    return Outcome(text, intent="target")


# ------------------------------------------------------------------ how_far
def _how_far_run(ctx: Context, args: dict) -> Outcome:
    return travel.how_far(ctx, args.get("place"))


# ------------------------------------------------------------------ ask_data
COULD_NOT_WORK_OUT = ("I couldn't work that out from your records. Try asking it another way, for example "
                      "for a day, a week or a month.")


def _ask_data_run(ctx: Context, args: dict) -> Outcome:
    """A question about the rider's own records that no fixed action answers: the model wrote the SELECT."""
    try:
        columns, rows, more = data_query.run(ctx, args["sql"])
    except data_query.QueryError as exc:
        log.warning("ask_data query refused or failed: %s | sql=%r", exc, args.get("sql", "")[:300])
        return Outcome(COULD_NOT_WORK_OUT, intent="ask_data", warnings=[f"query_failed: {exc}"])
    # What the query answers, in the model's own words: the rows of "the second-best weekday" do not say they are
    # the second best. Digits are masked, so this text can never supply a figure to the answer.
    found = re.sub(r"\d", "#", str(args.get("question") or ""))[:200]
    facts = {"the_query_found": found, "columns": columns, "rows": rows, "rows_shown": len(rows),
             "more_rows_not_shown": more, "today": ctx.today.isoformat()}
    # A what-if about the target needs the target itself, whether or not the query returned it: without it the
    # answer could only guess whether the target is met.
    target = tools.get_target(ctx.conn, ctx.user_id, ctx.today)
    facts["daily_income_target_today"] = round(target) if target else None
    return Outcome(data_query.plain_answer(rows, more), intent="ask_data", facts=facts, facts_for="data")


# ------------------------------------------------------------------ help
def _help_run(ctx: Context, args: dict) -> Outcome:
    """Anything outside the fixed features. The model answers it itself from the context (brain.SYSTEM_CONVERSE);
    the fixed help sentence is what is said without a model, or if its answer fails the number check."""
    fallback = replies.HELP
    if tools.get_pending(ctx.conn, ctx.user_id, ctx.now):
        # Something waits for a yes: the safest thing to say, with no model or a refused answer, is the question again.
        last = ctx.conn.execute("SELECT reply_english FROM messages WHERE user_id = ? ORDER BY id DESC LIMIT 1",
                                (ctx.user_id,)).fetchone()
        if last and last["reply_english"]:
            fallback = last["reply_english"]
    return Outcome(fallback, intent="help", facts=conversation.context(ctx), facts_for="conversation")


# ------------------------------------------------------------------ registry
_ENTRY = {
    "type": "object",
    "properties": {
        "type": {"type": ["string", "null"], "enum": ["income", "expense", "saving", None],
                 "description": "Omit when the rider did not say whether it was income or an expense"},
        "amount": {"type": "number", "description": "Rupees, between 1 and 50000"},
        "category": {"type": ["string", "null"], "enum": CATEGORIES + [None]},
        "platform": {"type": ["string", "null"], "enum": PLATFORMS + [None],
                     "description": "For income, the app it came from. For an expense, only when the cost belongs "
                                    "to one app (a penalty, commission or app fee); leave it out for shared costs "
                                    "like fuel"},
        "date": {"type": "string", "description": "ISO date YYYY-MM-DD; today unless the user said otherwise"},
    },
    "required": ["amount"],
    "additionalProperties": False,
}
_QUERY_KINDS = ["earnings", "spending", "profit", "platform_breakdown", "summary", "savings", "hours"]
_PERIODS = ["today", "yesterday", "this_week", "last_week", "this_month", "last_month", "last_30_days", "all"]


def build_registry() -> Registry:
    r = Registry()
    r.register(ActionSpec(
        "log_entries", "Record income, expenses or savings the user just reported. Needs the user's confirmation before saving.",
        {"type": "object", "properties": {
            "entries": {"type": "array", "minItems": 1, "maxItems": 10, "items": _ENTRY},
            "replace_waiting": {"type": "boolean", "description": "true only when the rider is CORRECTING entries "
                                "still waiting for confirmation; then send the full corrected list. Leave it out "
                                "when the rider adds something new: it is added to what is waiting"}},
         "required": ["entries"], "additionalProperties": False},
        _log_run, read_only=False, commit=_log_commit,
        summary="Log money earned, spent or saved, several amounts at once, for today or a past day up to 90 days back. "
                "Munshi reads it back and saves it only after the rider says yes; if it is unclear whether money came "
                "in or went out, it asks.",
        examples=("aaj Swiggy se 1400 aaye aur petrol 250 ka dala", "kal Zomato se 900 mile", "200 bachaye",
                  "Got 1400 from Uber, spent 60 on tea"),
        limits="Each amount from ₹1 to ₹50,000."))
    r.register(ActionSpec(
        "correct_entry", "Change the amount, category, platform or type of the most recent SAVED entry. Needs confirmation.",
        {"type": "object", "properties": {
            "amount": {"type": "number"}, "category": {"type": "string", "enum": CATEGORIES},
            "platform": {"type": "string", "enum": PLATFORMS}, "type": {"type": "string", "enum": ["income", "expense", "saving"]}},
         "additionalProperties": False},
        _correct_run, read_only=False, commit=_correct_commit,
        summary="Change the amount, category, app or type of the last saved entry, after a yes.",
        examples=("250 nahi 300 tha", "woh Zomato tha, Swiggy nahi", "that was income, not an expense"),
        limits="Only the last saved entry."))
    r.register(ActionSpec(
        "delete_entry", "Delete the most recent saved entry. Needs confirmation.",
        {"type": "object", "properties": {}, "additionalProperties": False}, _delete_run, read_only=False, commit=_delete_commit,
        summary="Delete the last saved entry, after a yes.",
        examples=("last entry delete karo", "pichli entry hatao", "undo"),
        limits="Only the last saved entry."))
    r.register(ActionSpec(
        "change_data",
        "Change or delete saved entries that correct_entry and delete_entry cannot reach: SEVERAL entries, or an "
        "entry that is not the last one, picked by date, app, category or amount. Write ONE SQLite statement on "
        "transactions(id, type, amount, category, platform, occurred_on, created_at): UPDATE transactions SET ... WHERE ... "
        "or DELETE FROM transactions WHERE .... Only the rider's own entries are there; today() is today's date, month_start() the first day of this month. "
        "Columns you may set: type, amount, category, platform, occurred_on. Never for the last entry alone "
        "(correct_entry / delete_entry), never to add money (log_entries) or set the target (set_target). It "
        "is read back to the rider and applied only after a yes.",
        {"type": "object", "properties": {
            "request": {"type": "string", "description": "What the rider wants changed, in English, for the log"},
            "sql": {"type": "string", "description": "One UPDATE transactions ... WHERE ... or DELETE FROM "
                                                     "transactions WHERE ... statement"}},
         "required": ["sql"], "additionalProperties": False},
        _change_run, read_only=False, commit=_change_commit,
        summary="Change or delete older entries, or several at once, after a yes.",
        examples=("kal ki saari Zomato entries Swiggy ki thi", "15 tareekh wali petrol entry 300 ki thi",
                  "chai wale saare kharche hata do"),
        limits=f"Up to {data_change.MAX_ROWS} entries at once; it cannot add new money or change the target."))
    r.register(ActionSpec(
        "query_summary", "Answer a question about the user's own money for a period (which app or day is BEST is `analyze`). kind=summary is the full report (use it for "
        "'aaj ka hisaab', 'how was my day'); platform_breakdown compares profit per app; profit or summary with a "
        "platform is that one app's own profit.",
        {"type": "object", "properties": {
            "kind": {"type": "string", "enum": _QUERY_KINDS}, "period": {"type": "string", "enum": _PERIODS},
            "category": {"type": ["string", "null"], "enum": CATEGORIES + [None]},
            "platform": {"type": ["string", "null"], "enum": PLATFORMS + [None]}},
         "required": ["kind"], "additionalProperties": False}, _query_run,
        summary="Totals of the rider's own money: earnings (by app, or incentives), spending (by category or app), "
                "profit, savings, each app's own profit, or the full daily summary. For today, yesterday, this or "
                "last week, this or last month, the last 30 days, or overall.",
        examples=("aaj ka hisaab", "is hafte kitna kamaya", "pichhle mahine petrol pe kitna kharcha hua",
                  "Swiggy se profit kitna hua", "har app ka profit batao"),
        limits="Named periods only; a particular date, a count or an average is looked up separately "
               "(ask_data). Hours worked are not tracked yet."))
    r.register(ActionSpec(
        "analyze", "Find a pattern in the user's own money: which weekday, platform, cost, week, area or shift is "
        "highest or lowest. Use for questions like 'which day is best for me', 'which app pays most after costs', "
        "'where does my money go', 'which week was worst', 'which area pays best', 'which shift earns most'. Not "
        "for a plain total (that is query_summary), and not for the second-best, one apart from a place the rider "
        "names, or a pattern narrowed by a shift, app, place or amount (that is ask_data).",
        {"type": "object", "properties": {
            "group_by": {"type": "string", "enum": analysis.GROUPS,
                         "description": "weekday: which day of the week; platform: which app; category: which "
                                        "kind of cost; week or day: which week or date; area: which part of the "
                                        "city (where they work); shift: which time of day (morning, lunch, "
                                        "afternoon, dinner, late night). Area and shift compare earnings only"},
            "measure": {"type": "string", "enum": analysis.MEASURES,
                        "description": "what to compare; leave out for income (costs for category)"},
            "period": {"type": "string", "enum": _PERIODS, "description": "leave out for the last 30 days"}},
         "required": ["group_by"], "additionalProperties": False}, _analyze_run,
        summary="Patterns in the rider's own money: which weekday, app, kind of cost, week, area or shift is "
                "highest or lowest.",
        examples=("kaunsa din sabse accha jaata hai", "kis app se kharche ke baad zyada bachta hai",
                  "paisa kahan jaata hai", "kaunsa hafta sabse kharab tha", "kis area mein zyada kamai hoti hai",
                  "kaunsa shift sabse accha hai"),
        limits="Needs a few days of entries; looks at the last 30 days unless asked otherwise. Area needs Share "
               "location turned on in the app; area and shift compare earnings only."))
    r.register(ActionSpec(
        "suggest", "Give the user one suggestion about their own money, found in their records: when to take a day "
        "off, a cost that is rising, whether their target fits, which app pays more per day, penalties. Use for "
        "'koi suggestion do', 'kya karun', 'paise kaise bachaun', 'petrol kaise kam karun', 'any tips'.",
        {"type": "object", "properties": {
            "topic": {"type": "string", "enum": suggestions.TOPICS,
                      "description": "what they asked about; leave out (or any) for a general request"}},
         "additionalProperties": False}, _suggest_run,
        summary="One suggestion from the rider's own records: the cheapest day to take off, a cost that is rising, "
                "whether the daily target fits, which app pays more per day, penalties adding up.",
        examples=("kya karun", "koi tip do", "petrol kaise kam karun", "kis din chhutti lun"),
        limits="Needs about a week of entries."))
    r.register(ActionSpec(
        "set_target", "Set or change the user's daily INCOME target in rupees (100 to 50000; out-of-range values get a friendly refusal). Needs confirmation.",
        {"type": "object", "properties": {"amount": {"type": "number"}},
         "required": ["amount"], "additionalProperties": False},
        _set_target_run, read_only=False, commit=_set_target_commit,
        summary="Set or change the daily income target, after a yes.",
        examples=("target 1500 rakho", "roz 2000 kamana hai", "set my daily target to 1800"),
        limits="From ₹100 to ₹50,000 a day."))
    r.register(ActionSpec(
        "get_target_progress", "Say how today's (or yesterday's) income compares with the daily target, plus the streak.",
        {"type": "object", "properties": {"day": {"type": "string", "enum": ["today", "yesterday"]}},
         "additionalProperties": False}, _progress_run,
        summary="How today's or yesterday's income compares with the daily target, and the streak of days it was met.",
        examples=("target kitna bacha", "kal target poora hua kya")))
    r.register(ActionSpec(
        "how_far", "How far a place is from where the rider is now (road distance and time), and whether it pays: "
        "their own earnings in that area against their usual day. Leave `place` out for 'where am I'. Use for "
        "'Koramangala kitna door hai', 'how far is Phoenix mall', 'wahan jaana worth hai', 'main kahan hoon'. Not "
        "for earnings or the target in a place ('Indiranagar mein kitna kamaya', 'sirf X mein kaam karun to "
        "target poora hoga'): that is ask_data.",
        {"type": "object", "properties": {
            "place": {"type": "string", "description": "the place the rider named, in its usual spelling: the "
                      "transcript may mis-spell it ('madapur' is Madhapur, 'nala gandla' is Nallagandla, 'hi tech "
                      "city' is HITEC City). Keep any area or city they said, e.g. 'Phoenix Marketcity Whitefield'"}},
         "additionalProperties": False}, _how_far_run,
        summary="How far a place is from where the rider is now, by road, and whether it pays: what they earned "
                "a day in that area lately against their usual day. Also says where they are.",
        examples=("Koramangala kitna door hai", "Indiranagar jaana worth hai kya", "how far is Phoenix Marketcity",
                  "main kahan hoon"),
        limits="Needs Share location turned on in the app. Distance and time only, not turn-by-turn directions; "
               "the time is without traffic: a busy road takes longer."))
    r.register(ActionSpec(
        "ask_data", "A question about the rider's OWN records that no other tool answers exactly: write one "
        "read-only SQLite SELECT that answers it. For example a particular date ('15 tareekh ko kitna kamaya'), "
        "counting ('kitne din kaam kiya', 'how many times did I buy petrol'), an average, the biggest or smallest "
        "single entry, days above or below an amount, the last few entries, a custom range of dates, comparing "
        "two periods the other tools do not name, how many days the target was met; and PLACES and choices "
        "with a condition of the rider's own: the second-best area ('first wala traffic mein hai'), the best "
        "area near them or in their evening shift, which area other than one they name, how far their "
        "best-paying areas are from where they are now, where they were when they earned most. Prefer "
        "query_summary, analyze, get_target_progress, suggest, how_far when one answers it fully. For a "
        "question about the target, return the target amount as a column too. With no period named, use all "
        "the records (do not limit to today). A what-if ('agar aaj sirf X mein kaam karun', 'if I work only "
        "in the evening') is answered from the rider's past average there, not from today's entries. "
        "`question` says in English what the query finds ('second-best weekday by earnings per day'). Return ONE row when the question asks for one number, with each column clearly named "
        "(total_income, days_worked, ...). To count or compare DAYS, add up per day in a subquery first: "
        "SELECT count(*) AS days FROM (SELECT occurred_on, sum(amount) AS s FROM transactions WHERE type = "
        "'income' GROUP BY occurred_on) WHERE s > 1000. "
        "Never put a number in the query that the rider did not say, except small ones like LIMIT 5.\n\n"
        + data_query.SCHEMA,
        {"type": "object", "properties": {
            "question": {"type": "string", "description": "what the query finds, in English, in a few words, "
                         "with the rider's conditions ('second-best area apart from Koramangala, per day')"},
            "sql": {"type": "string", "description": "one SQLite SELECT (or WITH ... SELECT) over the tables above"}},
         "required": ["question", "sql"], "additionalProperties": False}, _ask_data_run,
        summary="Any other question about the rider's own entries: a particular date, how many days they "
                "worked, an average, the biggest single expense, days above an amount, their last few entries, "
                "the second-best area to work in, the best-paying area near them and how far it is.",
        examples=("15 tareekh ko kitna kamaya", "is mahine kitne din kaam kiya", "sabse bada kharcha kaunsa tha",
                  "kitne din 1000 se zyada kamaya", "meri last 3 entries batao",
                  "pehla area traffic mein hai, doosra sabse accha area kaunsa hai",
                  "mere paas sabse zyada kamai wala area kaunsa hai"),
        limits="Only the rider's own entries, targets and shared locations: not hours worked, not other riders, "
               "not live traffic. Distances here are straight-line; how_far gives the road distance."))
    r.register(ActionSpec(
        "help", "Anything the other tools do not cover; the assistant answers it in its own words: repeating what it "
        "just said ('phir se bolo', 'kya kaha'), greetings and thanks, questions about Munshi or how to use it, "
        "unclear messages, and questions outside the rider's own money.",
        {"type": "object", "properties": {}, "additionalProperties": False}, _help_run))
    return r


REGISTRY = build_registry()
