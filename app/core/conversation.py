"""Everything outside the fixed features is answered by the model itself, with the picture it needs.

The fixed features (logging, corrections, the target, summaries, patterns, suggestions) stay as actions that code
checks and computes. Anything else - "say that again", a greeting, "how do I delete an entry?", an unclear
message, "what is the petrol price?" - goes to the `help` action, and the model answers it in its own words
from this context: what Munshi is and every question a rider can ask, the recent conversation (what the rider
said and what they heard), anything waiting for their yes, and their target. No scenario is coded here.

The one check that stays: a number in the answer must appear in this context or in the rider's message
(brain.Renderer.render_insight), because in a money app an invented figure does real harm.
"""
from . import replies, tools
from .registry import Context

# What a rider can do, with words they could actually say. The model points riders to these.
CAPABILITIES = [
    "Log money earned or spent, several at once: 'aaj Swiggy se 1400 aaye aur petrol 250 ka dala'. "
    "Munshi reads it back and saves it only after 'haan'.",
    "Correct or delete the last saved entry: '250 nahi 300 tha', 'last entry delete karo'.",
    "Ask about their own money for any day, week or month: 'aaj kitna kamaya', 'is hafte ka kharcha', "
    "'aaj ka hisaab' (the full daily summary), 'Swiggy se profit kitna hua'.",
    "Ask about patterns: 'kaunsa din sabse accha jaata hai', 'kis app se zyada bachta hai', 'paisa kahan jaata hai'.",
    "Ask for a suggestion from their own records: 'kya karun', 'petrol kaise kam karun', 'kis din chhutti lun'.",
    "Set or change a daily income target and hear progress: 'target 1500 rakho', 'target kitna bacha'.",
    "Speak in Hindi, Hinglish, English, Tamil, Kannada, Bengali, Telugu, Marathi or another Indian language; "
    "Munshi answers in the same language, out loud.",
]
PRINCIPLES = [
    "Every amount is read back and saved only after the rider says yes.",
    "Every figure Munshi tells is computed from the rider's own records; it never guesses a number.",
    "Munshi only knows the rider's own entries: not prices, news, weather, schemes or other people's money.",
    "Munshi does not give loans, investment or tax advice.",
    "Each rider's book is private to them. On this demo, sample entries can be cleared from the page.",
]


def context(ctx: Context, turns: int = 6) -> dict:
    """The picture the model answers from. Only what this rider has said and been told, plus fixed facts about
    Munshi: no other rider's data and no identity."""
    facts: dict = {"about_munshi": "Munshi is a voice-first money assistant for delivery and ride-hailing riders "
                                   "and other small workers in India.",
                   "what_the_rider_can_ask": CAPABILITIES, "how_munshi_works": PRINCIPLES,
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
    return facts
