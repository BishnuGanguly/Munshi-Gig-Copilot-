"""Tool layer: every number the user sees is computed here, in code, never by a model."""
import json
import sqlite3
from datetime import date, datetime, timedelta

from .validate import PLATFORM_COST_CATEGORIES


# ------------------------------------------------------------------ transactions
def add_transaction(conn: sqlite3.Connection, user_id: str, type: str, amount: float, category: str | None,
                    platform: str | None, day: str, area: str | None = None, shift: str | None = None) -> int:
    """`area` and `shift`: where and when it was logged, from the app (None when not known)."""
    row = conn.execute(
        "INSERT INTO transactions (user_id, type, amount, category, platform, occurred_on, area, shift) "
        "VALUES (?,?,?,?,?,?,?,?) RETURNING id",
        (user_id, type, round(float(amount), 2), category, platform, day, area, shift)).fetchone()
    conn.commit()
    return row[0]


def get_last_transaction(conn: sqlite3.Connection, user_id: str) -> dict | None:
    row = conn.execute("SELECT * FROM transactions WHERE user_id = ? ORDER BY id DESC LIMIT 1", (user_id,)).fetchone()
    return dict(row) if row else None


def update_transaction(conn: sqlite3.Connection, user_id: str, tx_id: int, **fields) -> bool:
    allowed = {"type", "amount", "category", "platform", "occurred_on"}
    fields = {k: v for k, v in fields.items() if k in allowed and v is not None}
    if not fields:
        return False
    sets = ", ".join(f"{k} = ?" for k in fields)
    cur = conn.execute(f"UPDATE transactions SET {sets} WHERE id = ? AND user_id = ?", (*fields.values(), tx_id, user_id))
    conn.commit()
    return cur.rowcount > 0


def delete_transaction(conn: sqlite3.Connection, user_id: str, tx_id: int) -> bool:
    cur = conn.execute("DELETE FROM transactions WHERE id = ? AND user_id = ?", (tx_id, user_id))
    conn.commit()
    return cur.rowcount > 0


# ------------------------------------------------------------------ summaries
def get_summary(conn: sqlite3.Connection, user_id: str, start: date | None, end: date | None,
                category: str | None = None, platform: str | None = None) -> dict:
    """Totals for a period. Returns income, expense, saving, profit, plus income_by_platform and
    expense_by_category (descending)."""
    where, args = ["user_id = ?"], [user_id]
    if start:
        where.append("occurred_on >= ?")
        args.append(start.isoformat())
    if end:
        where.append("occurred_on <= ?")
        args.append(end.isoformat())
    if category:
        where.append("category = ?")
        args.append(category)
    if platform:
        where.append("platform = ?")
        args.append(platform)
    rows = conn.execute(f"SELECT type, amount, category, platform FROM transactions WHERE {' AND '.join(where)}", args).fetchall()
    totals = {"income": 0.0, "expense": 0.0, "saving": 0.0}
    by_platform: dict[str, float] = {}
    by_category: dict[str, float] = {}
    expense_by_platform: dict[str, float] = {}
    for r in rows:
        totals[r["type"]] += r["amount"]
        if r["type"] == "income" and r["platform"]:
            by_platform[r["platform"]] = by_platform.get(r["platform"], 0.0) + r["amount"]
        if r["type"] == "expense":
            by_category[r["category"] or "other"] = by_category.get(r["category"] or "other", 0.0) + r["amount"]
            if r["platform"]:
                expense_by_platform[r["platform"]] = expense_by_platform.get(r["platform"], 0.0) + r["amount"]
    return {
        **{k: round(v, 2) for k, v in totals.items()},
        "profit": round(totals["income"] - totals["expense"], 2),
        "count": len(rows),
        "income_by_platform": dict(sorted(((k, round(v, 2)) for k, v in by_platform.items()), key=lambda kv: -kv[1])),
        "expense_by_category": dict(sorted(((k, round(v, 2)) for k, v in by_category.items()), key=lambda kv: -kv[1])),
        "expense_by_platform": _desc(expense_by_platform),
    }


def _desc(d: dict) -> dict:
    return dict(sorted(((k, round(v, 2)) for k, v in d.items()), key=lambda kv: (-kv[1], kv[0])))


def platform_breakdown(conn: sqlite3.Connection, user_id: str, start: date | None, end: date | None) -> dict:
    """Profit per platform, honestly: a platform's income minus the costs that belong to that platform alone
    (a penalty or commission logged against it). Shared costs - fuel, repairs, recharge, anything logged
    without a platform - are reported separately and never split between platforms by guesswork.

    Returns {"platforms": {name: {"income", "costs", "costs_by_category", "net", "days"}}, ordered by net,
             "shared": {"total", "by_category"}}. `days` is how many days that platform had income."""
    where, args = ["user_id = ?"], [user_id]
    if start:
        where.append("occurred_on >= ?")
        args.append(start.isoformat())
    if end:
        where.append("occurred_on <= ?")
        args.append(end.isoformat())
    rows = conn.execute(
        f"SELECT type, amount, category, platform, occurred_on FROM transactions WHERE {' AND '.join(where)}",
        args).fetchall()
    plats: dict[str, dict] = {}
    shared: dict[str, float] = {}
    days: dict[str, set] = {}

    def plat(name):
        return plats.setdefault(name, {"income": 0.0, "costs": 0.0, "costs_by_category": {}})

    for r in rows:
        if r["type"] == "income" and r["platform"]:
            plat(r["platform"])["income"] += r["amount"]
            days.setdefault(r["platform"], set()).add(r["occurred_on"])
        elif r["type"] == "expense":
            cat = r["category"] or "other"
            if r["platform"] and cat in PLATFORM_COST_CATEGORIES:
                p = plat(r["platform"])
                p["costs"] += r["amount"]
                p["costs_by_category"][cat] = p["costs_by_category"].get(cat, 0.0) + r["amount"]
            else:
                shared[cat] = shared.get(cat, 0.0) + r["amount"]
    out = {}
    for name, p in plats.items():
        out[name] = {"income": round(p["income"], 2), "costs": round(p["costs"], 2),
                     "costs_by_category": _desc(p["costs_by_category"]),
                     "net": round(p["income"] - p["costs"], 2), "days": len(days.get(name, ()))}
    ordered = dict(sorted(out.items(), key=lambda kv: (-kv[1]["net"], kv[0])))
    return {"platforms": ordered, "shared": {"total": round(sum(shared.values()), 2), "by_category": _desc(shared)}}


def recent_daily_income(conn: sqlite3.Connection, user_id: str, before: date, days: int = 7) -> tuple[float, int]:
    """Average income per WORKING day over the `days` days before `before` (days with no income are rest
    days and are left out, so a day off does not drag the average down). Returns (average, working_days)."""
    rows = conn.execute(
        "SELECT occurred_on, SUM(amount) AS total FROM transactions WHERE user_id = ? AND type = 'income' "
        "AND occurred_on >= ? AND occurred_on < ? GROUP BY occurred_on",
        (user_id, (before - timedelta(days=days)).isoformat(), before.isoformat())).fetchall()
    totals = [r["total"] for r in rows if r["total"] > 0]
    return (round(sum(totals) / len(totals), 2) if totals else 0.0), len(totals)


# ------------------------------------------------------------------ daily income target
def set_target(conn: sqlite3.Connection, user_id: str, amount: float, effective_from: date) -> None:
    """Record a new daily income target. Older rows are kept so past days are judged by the target then."""
    conn.execute("INSERT INTO targets (user_id, amount, effective_from) VALUES (?,?,?)",
                 (user_id, round(float(amount), 2), effective_from.isoformat()))
    conn.commit()


def get_target(conn: sqlite3.Connection, user_id: str, on: date) -> float | None:
    """The target in force on a day (latest one whose effective_from is on or before it)."""
    row = conn.execute(
        "SELECT amount FROM targets WHERE user_id = ? AND effective_from <= ? ORDER BY effective_from DESC, id DESC LIMIT 1",
        (user_id, on.isoformat())).fetchone()
    return row["amount"] if row else None


def target_progress(conn: sqlite3.Connection, user_id: str, day: date) -> dict | None:
    """Income vs target for one day, or None when no target was in force that day."""
    target = get_target(conn, user_id, day)
    if target is None:
        return None
    income = get_summary(conn, user_id, day, day)["income"]
    return {"day": day.isoformat(), "target": target, "income": income, "remaining": round(max(0.0, target - income), 2),
            "met": income >= target}


def target_streak(conn: sqlite3.Connection, user_id: str, today: date, max_days: int = 60) -> int:
    """Consecutive days on which the target was met, counting back from today (or yesterday if today isn't met yet)."""
    p = target_progress(conn, user_id, today)
    day = today if (p and p["met"]) else today - timedelta(days=1)
    streak = 0
    for _ in range(max_days):
        p = target_progress(conn, user_id, day)
        if not (p and p["met"]):
            break
        streak += 1
        day -= timedelta(days=1)
    return streak


# ------------------------------------------------------------------ pending (unconfirmed) actions
PENDING_MINUTES = 30


def set_pending(conn: sqlite3.Connection, user_id: str, payload: dict, now: datetime) -> None:
    conn.execute("INSERT INTO pending (user_id, payload, created_at) VALUES (?,?,?) ON CONFLICT (user_id) "
                 "DO UPDATE SET payload = excluded.payload, created_at = excluded.created_at",
                 (user_id, json.dumps(payload), now.isoformat()))
    conn.commit()


def get_pending(conn: sqlite3.Connection, user_id: str, now: datetime) -> dict | None:
    """The user's unconfirmed action, or None. Anything older than PENDING_MINUTES is dropped."""
    row = conn.execute("SELECT payload, created_at FROM pending WHERE user_id = ?", (user_id,)).fetchone()
    if not row:
        return None
    age = (now - datetime.fromisoformat(row["created_at"])).total_seconds() / 60
    if age > PENDING_MINUTES:
        clear_pending(conn, user_id)
        return None
    return json.loads(row["payload"])


def clear_pending(conn: sqlite3.Connection, user_id: str) -> None:
    conn.execute("DELETE FROM pending WHERE user_id = ?", (user_id,))
    conn.commit()
