"""Everything outside the fixed features is answered by the model itself, with the picture it needs.

The fixed features (logging, corrections, the target, summaries, patterns, suggestions) stay as actions that code
checks and computes. Anything else - "say that again", a greeting, "how do I delete an entry?", an unclear
message, "what is the petrol price?" - goes to the `help` action, and the model answers it in its own words
from this context: what Munshi is and every question a rider can ask (built from the actions' own descriptions
in app/core/actions.py, so it never drifts from the code), the recent conversation (what the rider
said and what they heard), anything waiting for their yes, and their target. No scenario is coded here.

The one check that stays: a number in the answer must appear in this context or in the rider's message
(brain.Renderer.render_insight), because in a money app an invented figure does real harm.
"""
from . import replies, tools
from .registry import Context


def registry():
    from .actions import REGISTRY       # here, not at the top: actions imports this module for `help`
    return REGISTRY

PRINCIPLES = [
    "Every amount is read back and saved only after the rider says yes.",
    "Every figure Munshi tells is computed from the rider's own records; it never guesses a number.",
    ("Munshi knows the rider's own entries and its checked articles on government schemes, gig-worker laws and "
     "safety: not prices, news, weather or other people's money."),
    "Munshi does not give loans, investment or tax advice.",
    "Each rider's book is private to them. On this demo, sample entries can be cleared from the page.",
    ("Riders speak in Hindi, Hinglish, English, Tamil, Telugu, Kannada, Bengali, Marathi, Gujarati, Malayalam, "
     "Punjabi or Odia; Munshi answers in the same language, out loud."),
]

# Everything Munshi does, in the groups a rider would name. Asked "kya kya kar sakte ho", the model once named
# only logging and gave two Swiggy examples: told only the per-action list (what_the_rider_can_ask) and to be
# short, it picked the first one or two. This list is what it names in full for that question. Areas sit inside
# the "compare" group: as a group of their own, the model dropped them in about one answer in three.
OVERVIEW = [
    "Record money earned, spent or saved by voice, several amounts at once, read back and saved after a yes",
    "Tell what was really kept after costs, and the hisaab for today, yesterday, a week or a month",
    "A daily income target: how much is left today, and the streak",
    ("Compare days, apps, areas and shifts (areas with Share location on: which area pays best, how far a place "
     "is), show where the money goes, and give a tip from the rider's own records"),
    "Answer any other question about the rider's own entries, and fix or delete any entry, after a yes",
    "Government schemes (e-Shram, health cover, pension, insurance), gig-worker laws and safety, from checked sources",
    "All of it in 10 Indian languages and English, by voice",
]


def context(ctx: Context, turns: int = 6) -> dict:
    """The picture the model answers from. Only what this rider has said and been told, plus fixed facts about
    Munshi: no other rider's data and no identity."""
    facts: dict = {"about_munshi": "Munshi is a voice-first money assistant for delivery and ride-hailing riders "
                                   "and other small workers in India.",
                   "everything_munshi_does": OVERVIEW,
                   "what_the_rider_can_ask": registry().guide(), "how_munshi_works": PRINCIPLES,
                   "today": ctx.today.isoformat()}
    target = tools.get_target(ctx.conn, ctx.user_id, ctx.today)
    if target is not None:
        facts["daily_target_rupees"] = int(target) if target == int(target) else target
    pending = tools.get_pending(ctx.conn, ctx.user_id, ctx.now)
    if pending:
        facts["waiting_for_the_riders_yes"] = pending.get("action")
        if pending.get("entries"):
            facts["entries_waiting"] = [replies.describe_entry(e, ctx.today) if e.get("type") else
                                        f"₹{e.get('amount'):g}, income or expense not yet known"
                                        for e in pending["entries"]]
    rows = ctx.conn.execute(
        "SELECT transcript, reply_user_language, reply_english FROM messages WHERE user_id = ? "
        "ORDER BY id DESC LIMIT ?", (ctx.user_id, turns)).fetchall()
    facts["conversation_so_far"] = [
        {"rider_said": r["transcript"], "munshi_said": r["reply_user_language"] or r["reply_english"]}
        for r in reversed(rows)]
    if facts["conversation_so_far"]:
        # Named on its own: told only the list, the model once repeated an older reply for "phir se bolo".
        facts["your_last_message"] = facts["conversation_so_far"][-1]["munshi_said"]
    return facts
