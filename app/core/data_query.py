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
import re
import sqlite3
import time
from datetime import date, datetime

from . import places, tools, validate
from .registry import Context
from .travel import position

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
  area: the part of the city the rider was in when it was logged, or NULL. shift: {_q(places.SHIFT_NAMES)} or NULL.
  created_at: when it was logged, 'YYYY-MM-DD HH:MM:SS' UTC.
days(day TEXT, weekday TEXT, income REAL, expense REAL, saving REAL, profit REAL, target REAL, target_met INTEGER)
  one row per day with any entry: the totals of that day, the daily income target in force (NULL if none) and \
target_met 1/0 (income >= target). The easiest table for questions about days.
targets(amount REAL, effective_from TEXT)
  the daily INCOME target in rupees, in force from that day until the next row.
presence(at TEXT, day TEXT, shift TEXT, lat REAL, lon REAL, city TEXT, area TEXT)
  where the rider's phone was when they used the app (only with Share location on); at is IST time. Often \
empty: for where money was earned or spent, use transactions.area, not presence.
areas(city TEXT, area TEXT, lat REAL, lon REAL)
  the named areas Munshi knows, with the approximate centre of each.
Functions: today() is today's date 'YYYY-MM-DD' (use it, never date('now')). month_start() is the first day \
of this month 'YYYY-MM-01' (use it for "this month": occurred_on >= month_start()). here_lat(), here_lon(), \
here_area(), here_city(): where the rider is now, NULL when not known (no recent shared location). \
home_city(): the city the rider works in, NULL when not known. target_today(): the daily income target in \
force today, NULL when none is set (never write the target amount yourself: use target_today()). km(lat1, lon1, lat2, lon2): straight-line \
distance in km, rounded to 0.1.
Period: filter on dates ONLY when the rider named a period (aaj/today, this week, last 10 days, this month...). \
"kul", "total", "ab tak", "kitna kamaya" with no period means all records: no date filter at all.
A place the rider ruled out ("X has traffic", "X ke alawa", "uske baad") is removed with area != 'X': the first \
remaining row is then the answer, so do not ALSO skip a row with OFFSET.
SQLite dialect: date(today(), '-6 days'), strftime('%Y-%m', today()), LIMIT 1 OFFSET 1 for the second.
A question about DAYS ("kitne din 1500 se zyada kamaya", "days I earned over 1000") compares each day's TOTAL \
income, never one entry: SELECT count(*) FROM days WHERE income > 1500 AND day >= month_start().
Compare areas, shifts or apps by earnings PER WORKING DAY (sum / count of distinct days), not by totals: a rider \
works more days in some places. Round rupee averages to whole rupees with round(x). Keep the columns the rider \
needs to hear (the area, its figure, its distance). A distance is NULL when the rider's location is not known: \
still return the rows (do not filter on here_lat()), so the rider hears the answer without the distance.
Examples:
  earnings per working day by area, best first: SELECT area, round(sum(amount) / count(DISTINCT occurred_on)) \
AS per_day, count(DISTINCT occurred_on) AS days FROM transactions WHERE type = 'income' AND area IS NOT NULL \
AND occurred_on >= date(today(), '-29 days') GROUP BY area ORDER BY per_day DESC
  how far each of those areas is: join areas a ON a.area = t.area AND a.city = home_city(), then \
km(here_lat(), here_lon(), a.lat, a.lon)"""


_LITERAL = re.compile(r"'((?:[^']|'')*)'")
_DATE_WORDS = {"day", "days", "week", "weeks", "month", "months", "year", "years", "hour", "hours", "minute",
               "minutes", "second", "seconds", "weekday", "start", "of"}


def check_date_modifiers(sql: str) -> None:
    """SQLite answers an invalid date modifier ('day 0', 'start of week') with NULL, silently: a count over
    those dates is then 0 and the rider hears a wrong answer ("you filled petrol 0 times"). A string that looks
    like a modifier must work as one; if it does not, the query is refused, so the model can fix it."""
    probe = sqlite3.connect(":memory:")
    try:
        for literal in _LITERAL.findall(sql):
            words = re.findall(r"[a-z]+", literal.lower())
            if words and set(words) <= _DATE_WORDS and \
                    probe.execute("SELECT date('2026-01-15', ?)", (literal,)).fetchone()[0] is None:
                raise QueryError(f"invalid date modifier '{literal}' (SQLite would silently give NULL)")
    finally:
        probe.close()


_NOW_LITERAL = re.compile(r"'\s*(?:now|today)\s*(?:\(\s*\))?\s*'", re.IGNORECASE)    # also 'today()' quoted:
# live, date('today()', '-1 day') is NULL in SQLite and a change to yesterday's entries matched nothing
_MONTH_LITERAL = re.compile(r"'\s*month_start\s*\(\s*\)\s*'", re.IGNORECASE)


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


_DAYS_VIEW = """
CREATE VIEW days AS
SELECT d.day,
       CASE CAST(strftime('%w', d.day) AS INTEGER) WHEN 0 THEN 'Sunday' WHEN 1 THEN 'Monday' WHEN 2 THEN 'Tuesday'
            WHEN 3 THEN 'Wednesday' WHEN 4 THEN 'Thursday' WHEN 5 THEN 'Friday' ELSE 'Saturday' END AS weekday,
       d.income, d.expense, d.saving, d.income - d.expense AS profit, tg.amount AS target,
       CASE WHEN tg.amount IS NULL THEN NULL WHEN d.income >= tg.amount THEN 1 ELSE 0 END AS target_met
FROM (SELECT occurred_on AS day,
             total(CASE WHEN type = 'income' THEN amount END) AS income,
             total(CASE WHEN type = 'expense' THEN amount END) AS expense,
             total(CASE WHEN type = 'saving' THEN amount END) AS saving
      FROM transactions GROUP BY occurred_on) d
LEFT JOIN targets tg ON tg.rowid = (SELECT t.rowid FROM targets t WHERE t.effective_from <= d.day
                                    ORDER BY t.effective_from DESC, t.rowid DESC LIMIT 1);
"""


def _where(ctx: Context) -> tuple[places.Place | None, str | None]:
    """(where the rider is now, if recent enough; the city they work in). From their own presence rows, or, with
    none, from the areas their entries were logged in."""
    here = position(ctx.conn, ctx.user_id, ctx.now)
    place = places.locate(*here) if here else None
    row = ctx.conn.execute("SELECT city, count(*) AS n FROM presence WHERE user_id = ? AND city IS NOT NULL "
                           "GROUP BY city ORDER BY n DESC LIMIT 1", (ctx.user_id,)).fetchone()
    city = row[0] if row else None
    if city is None:
        logged = {r[0]: r[1] for r in ctx.conn.execute(
            "SELECT area, count(*) FROM transactions WHERE user_id = ? AND area IS NOT NULL GROUP BY area",
            (ctx.user_id,))}
        scores = {c: sum(logged.get(a, 0) for a in names) for c, names in places.AREAS.items()}
        best = max(scores, key=scores.get, default=None)
        city = best if best and scores[best] > 0 else None
    return place, (place.city if place and place.city else city)


def _km(lat1, lon1, lat2, lon2):
    if None in (lat1, lon1, lat2, lon2):
        return None
    try:
        # (0, 0) is in the sea off Africa, never a rider's place: a query that wrote COALESCE(here_lat(), 0) with
        # no location shared once told a rider their best area was 8666.9 km away. No location means no distance.
        if (float(lat1), float(lon1)) == (0.0, 0.0) or (float(lat2), float(lon2)) == (0.0, 0.0):
            return None
        return round(places.km(float(lat1), float(lon1), float(lat2), float(lon2)), 1)
    except (TypeError, ValueError):
        return None


def sandbox(ctx: Context) -> sqlite3.Connection:
    """An in-memory database with a copy of this rider's rows, read-only from here on."""
    box = sqlite3.connect(":memory:")
    box.executescript("""
        CREATE TABLE transactions (id INTEGER, type TEXT, amount REAL, category TEXT, platform TEXT,
                                   occurred_on TEXT, area TEXT, shift TEXT, created_at TEXT);
        CREATE TABLE targets (amount REAL, effective_from TEXT);
        CREATE TABLE presence (at TEXT, day TEXT, shift TEXT, lat REAL, lon REAL, city TEXT, area TEXT);
        CREATE TABLE areas (city TEXT, area TEXT, lat REAL, lon REAL);""" + _DAYS_VIEW)
    cols = "id, type, amount, category, platform, occurred_on, area, shift, created_at"
    rows = ctx.conn.execute(f"SELECT {cols} FROM transactions WHERE user_id = ? ORDER BY id",
                            (ctx.user_id,)).fetchall()
    box.executemany(f"INSERT INTO transactions ({cols}) VALUES (?,?,?,?,?,?,?,?,?)",
                    [tuple(_plain(v) for v in r) for r in rows])
    targets = ctx.conn.execute("SELECT amount, effective_from FROM targets WHERE user_id = ? ORDER BY id",
                               (ctx.user_id,)).fetchall()
    box.executemany("INSERT INTO targets VALUES (?, ?)", [tuple(_plain(v) for v in r) for r in targets])
    seen = ctx.conn.execute("SELECT at, day, minute, lat, lon, city, area FROM presence WHERE user_id = ? "
                            "ORDER BY at", (ctx.user_id,)).fetchall()
    box.executemany("INSERT INTO presence VALUES (?,?,?,?,?,?,?)",
                    [(_plain(r[0]), _plain(r[1]), places.shift_of(int(r[2])), _plain(r[3]), _plain(r[4]), r[5], r[6])
                     for r in seen])
    box.executemany("INSERT INTO areas VALUES (?,?,?,?)",
                    [(c, a, lat, lon) for c, named in places.AREAS.items() for a, (lat, lon) in named.items()])
    box.commit()
    today = ctx.today.isoformat()
    place, city = _where(ctx)
    box.create_function("today", 0, lambda: today, deterministic=True)
    month_start = ctx.today.replace(day=1).isoformat()
    box.create_function("month_start", 0, lambda: month_start, deterministic=True)
    box.create_function("here_lat", 0, lambda: place.lat if place else None, deterministic=True)
    box.create_function("here_lon", 0, lambda: place.lon if place else None, deterministic=True)
    box.create_function("here_area", 0, lambda: place.area if place else None, deterministic=True)
    box.create_function("here_city", 0, lambda: place.city if place else None, deterministic=True)
    box.create_function("home_city", 0, lambda: city, deterministic=True)
    box.create_function("km", 4, _km, deterministic=True)
    for name, fmt in (("weekday_name", "%A"), ("weekday_short", "%a"), ("month_name", "%B"), ("month_short", "%b")):
        box.create_function(name, 1, lambda v, f=fmt: _day_name(v, f), deterministic=True)
    target = tools.get_target(ctx.conn, ctx.user_id, ctx.today)
    box.create_function("target_today", 0, lambda: target, deterministic=True)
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


# SQLite has no %A or %B: strftime('%A', day) is NULL, every day groups as one, and live "which is my second
# best weekday" found nothing. Such a call is read as the weekday or month name the model meant.
_NAMED = re.compile(r"(?i)\bstrftime\(\s*'%([AaBb])'\s*,")
_NAME_FN = {"A": "weekday_name(", "a": "weekday_short(", "B": "month_name(", "b": "month_short("}


def _day_name(value, fmt: str):
    try:
        return datetime.fromisoformat(str(value)[:10]).strftime(fmt)
    except (TypeError, ValueError):
        return None


def run(ctx: Context, sql: str) -> tuple[list[str], list[dict], bool]:
    """Run one read-only query on a copy of the rider's records. Returns (columns, rows, more_rows_left)."""
    sql = (sql or "").strip().rstrip(";").strip()
    if not sql:
        raise QueryError("empty query")
    if len(sql) > MAX_SQL_CHARS:
        raise QueryError("query too long")
    if not sql.split(None, 1)[0].lower() in ("select", "with"):
        raise QueryError("only SELECT is allowed")
    # 'now' or 'today' as a date string is the server's UTC date, or nothing at all: the rider's today is meant.
    sql = _NOW_LITERAL.sub(f"'{ctx.today.isoformat()}'", sql)
    sql = _MONTH_LITERAL.sub(f"'{ctx.today.replace(day=1).isoformat()}'", sql)
    sql = _NAMED.sub(lambda m: _NAME_FN[m.group(1)], sql)
    check_date_modifiers(sql)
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
