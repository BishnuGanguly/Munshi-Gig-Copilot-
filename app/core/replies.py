"""Reply wording: short English sentences that reword cleanly into other languages.
Amounts are digits with the rupee sign; every figure is computed by tools.py, never by a model."""
from datetime import date


def fmt_money(n: float) -> str:
    n = round(float(n), 2)
    whole, _, frac = f"{abs(n):.2f}".partition(".")
    head, tail = whole[:-3], whole[-3:]
    if head:
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups) + "," + tail
    text = whole if frac == "00" else f"{whole}.{frac}"
    return ("-" if n < 0 else "") + "₹" + text


def profit_or_loss(n: float, profit_word: str = "profit") -> str:
    """'profit ₹480', or 'a loss of ₹300 (spent more than earned)'. A loss is never a negative amount: a
    rewording drops a minus sign easily ("profit -₹300" became "profit ₹300"), and a rider hears it wrong."""
    if round(float(n), 2) >= 0:
        return f"{profit_word} {fmt_money(n)}"
    return f"a loss of {fmt_money(-n)} (spent more than earned)"


def describe_entry(e: dict, today: date) -> str:
    amount = fmt_money(e["amount"])
    t = e["type"]
    if t == "income":
        text = f"income {amount}" + (f" from {e['platform']}" if e.get("platform") else "")
    elif t == "saving":
        text = f"saving {amount}"
    else:
        cat = e.get("category")
        text = f"expense {amount}" + (f" on {cat}" if cat and cat != "other" else "")
        text += f" for {e['platform']}" if e.get("platform") else ""
    d = date.fromisoformat(e["date"])
    if d != today:
        text += " (yesterday)" if (today - d).days == 1 else f" ({d.isoformat()})"
    return text


def describe_tx(tx: dict, today: date) -> str:
    return describe_entry({"type": tx["type"], "amount": tx["amount"], "category": tx["category"],
                           "platform": tx["platform"], "date": tx["occurred_on"]}, today)


HELP = ("I can record what you earn and spend by voice, and tell you what you really kept after costs. Ask for "
        "today's or this week's hisaab, set a daily target, compare days and apps, get a tip, ask any question "
        "about your entries, or fix one. With location on, I tell you which area pays best. I also answer "
        "questions on government schemes like e-Shram, and safety. For example, say: Got 1400 from Swiggy, "
        "spent 250 on petrol.")
MODEL_KEY_NOT_SET = ("The language model key is not set, so I cannot understand messages yet. "
                     "Yes and no still work.")
NOT_UNDERSTOOD = ("Sorry, I could not understand. Try: Got 1400 from Swiggy, or spent 250 on petrol, "
                  "or ask: How much did I earn this week?")
NOTHING_PENDING = "There is nothing waiting for confirmation."
NO_ENTRIES = "You have no saved entries yet."
BAD_DATE = ("I could not use that date. An entry can be dated today or up to 90 days back, not in the future. "
            "Please say it again.")
BAD_AMOUNT = "I could not use that amount. Amounts must be between ₹1 and ₹50,000. Please say it again."
