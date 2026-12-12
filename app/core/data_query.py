"""Questions about the rider's own records that no fixed action answers: the model writes one SELECT.

"How much did I earn on the 15th", "how many days did I work this month", "my biggest single expense", "on how
many days did I cross 1000" - each is easy in SQL and would otherwise need its own action. The router model
writes the query from the schema below; this module runs it where it can do no harm and hands back the rows.

Where it runs: a throwaway in-memory SQLite database holding a copy of THIS rider's rows only, built for the one
question and dropped after it. So a query cannot see another rider (their rows are not there), cannot change
anything (the copy is read-only, and thrown away anyway), and cannot reach a file or the network. On top of that,
an authorizer allows reading and nothing else (no ATTACH, no PRAGMA, no writes), one statement only, a time
limit and a row limit. The same copy works whether the app runs on SQLite or Postgres.

The rows then become facts; the rider hears an answer the model words from them, under the same number check as
every other answer (brain.Renderer.render_insight): a figure not in the rows is refused.
"""
import logging
import sqlite3
import time
from datetime import date

from . import places, validate
from .registry import Context

log = logging.getLogger("munshi.data_query")

MAX_ROWS = 25            # what the model is shown; a spoken answer never needs more
MAX_SQL_CHARS = 2000
TIME_LIMIT_S = 1.0

# What the model is told. Column names match the real tables, minus what it must not see or need
# (user_id: every row is the rider's; source: sample or not). The value lists come from the code itself.
def _q(values) -> str:
    return ", ".join(f"'{v}'" for v in values)


SCHEMA = f"""Tables (only this rider's own records; there is no user column - every row is theirs):
transactions(id INTEGER, type TEXT, amount REAL, category TEXT, platform TEXT, occurred_on TEXT, area TEXT, \
shift TEXT, created_at TEXT)
  type: 'income' (money earned), 'expense' (money spent) or 'saving' (money put aside: not an expense).
  amount: rupees, always positive; type says the direction. Profit = income minus expense (savings left out); \
it can be negative: a loss.
  category: income - {_q(validate.INCOME_CATEGORIES)}; expense - {_q(validate.CATEGORIES)}; saving - 'savings'.
  platform: {_q(validate.PLATFORMS)} or NULL (a shared cost such as fuel has none).
  occurred_on: the day it happened, 'YYYY-MM-DD'.
  area: the part of the city it was logged in, or NULL. shift: {_q(places.SHIFT_NAMES)} or NULL.
  created_at: when it was logged, 'YYYY-MM-DD HH:MM:SS' UTC.
targets(amount REAL, effective_from TEXT)
  the daily INCOME target in rupees, in force from that day until the next row.
SQLite dialect. today() returns today's date as 'YYYY-MM-DD': use it, never date('now'). For example \
date(today(), '-6 days'), strftime('%Y-%m', today()). strftime('%w', occurred_on) is the weekday, '0' = Sunday."""


class QueryError(ValueError):
    """The query was refused or failed. The message is for the log, never for the rider."""


_ALLOWED = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION}
if hasattr(sqlite3, "SQLITE_RECURSIVE"):
    _ALLOWED.add(sqlite3.SQLITE_RECURSIVE)       # WITH RECURSIVE, e.g. to list every day of a month


def _authorize(action, arg1, arg2, dbname, source):
    return sqlite3.SQLITE_OK if action in _ALLOWED else sqlite3.SQLITE_DENY


def _plain(value):
    """A value as SQLite stores it: Postgres gives Decimal, date and datetime."""
    if value is None or isinstance(value, (int, float, str)):
        return value
    if isinstance(value, date):           # date and datetime
        return value.isoformat(sep=" ") if hasattr(value, "hour") else value.isoformat()
    try:
        return float(value)               # Decimal
    except (TypeError, ValueError):
        return str(value)


def sandbox(ctx: Context) -> sqlite3.Connection:
    """An in-memory database with a copy of this rider's rows, read-only from here on."""
    box = sqlite3.connect(":memory:")
    box.executescript("""
        CREATE TABLE transactions (id INTEGER, type TEXT, amount REAL, category TEXT, platform TEXT,
                                   occurred_on TEXT, area TEXT, shift TEXT, created_at TEXT);
        CREATE TABLE targets (amount REAL, effective_from TEXT);""")
    cols = "id, type, amount, category, platform, occurred_on, area, shift, created_at"
    rows = ctx.conn.execute(f"SELECT {cols} FROM transactions WHERE user_id = ? ORDER BY id",
                            (ctx.user_id,)).fetchall()
    box.executemany(f"INSERT INTO transactions ({cols}) VALUES (?,?,?,?,?,?,?,?,?)",
                    [tuple(_plain(v) for v in r) for r in rows])
    targets = ctx.conn.execute("SELECT amount, effective_from FROM targets WHERE user_id = ? ORDER BY id",
                               (ctx.user_id,)).fetchall()
    box.executemany("INSERT INTO targets VALUES (?, ?)", [tuple(_plain(v) for v in r) for r in targets])
    box.commit()
    today = ctx.today.isoformat()
    box.create_function("today", 0, lambda: today, deterministic=True)
    box.execute("PRAGMA query_only = 1")
    box.set_authorizer(_authorize)
    return box


def _number(v):
    """Rounded to paise. A negative value is handed over as words ("a loss of 300"), never as -300: the model
    could drop the sign and say a loss as a profit (see tests/test_loss_days.py)."""
    if isinstance(v, float):
        v = round(v, 2)
        v = int(v) if v.is_integer() else v
    if isinstance(v, (int, float)) and not isinstance(v, bool) and v < 0:
        return f"a loss of {-v:g}"
    return v


def run(ctx: Context, sql: str) -> tuple[list[str], list[dict], bool]:
    """Run one read-only query on a copy of the rider's records. Returns (columns, rows, more_rows_left)."""
    sql = (sql or "").strip().rstrip(";").strip()
    if not sql:
        raise QueryError("empty query")
    if len(sql) > MAX_SQL_CHARS:
        raise QueryError("query too long")
    if not sql.split(None, 1)[0].lower() in ("select", "with"):
        raise QueryError("only SELECT is allowed")
    box = sandbox(ctx)
    deadline = time.monotonic() + TIME_LIMIT_S
    box.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 10_000)
    try:
        cur = box.execute(sql)            # sqlite3 refuses a second statement ("one statement at a time")
        if cur.description is None:
            raise QueryError("not a query")
        columns = [d[0] for d in cur.description]
        fetched = cur.fetchmany(MAX_ROWS + 1)
    except sqlite3.Error as exc:
        raise QueryError(f"{type(exc).__name__}: {exc}") from None
    except sqlite3.Warning as exc:        # e.g. "You can only execute one statement at a time."
        raise QueryError(f"{type(exc).__name__}: {exc}") from None
    finally:
        box.close()
    rows = [{c: _number(v) for c, v in zip(columns, r)} for r in fetched[:MAX_ROWS]]
    return columns, rows, len(fetched) > MAX_ROWS


def _say(v) -> str:
    if isinstance(v, float):
        return f"{v:,.2f}"
    if isinstance(v, int):
        return f"{v:,}"
    return "none" if v is None else str(v)


def plain_answer(rows: list[dict], more: bool) -> str:
    """What is said without a model (or when its wording is refused): the rows, read out plainly."""
    if not rows or all(v is None for v in rows[0].values()) and len(rows) == 1:
        return "I found nothing in your records for that."
    if len(rows) == 1 and len(rows[0]) == 1:
        return f"From your records: {_say(next(iter(rows[0].values())))}."
    lines = ["; ".join(f"{c.replace('_', ' ')}: {_say(v)}" for c, v in r.items()) for r in rows[:5]]
    tail = " and more." if more or len(rows) > 5 else "."
    return "From your records: " + " | ".join(lines) + tail
