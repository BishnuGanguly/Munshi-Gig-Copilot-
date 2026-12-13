"""Changes to the rider's saved entries that no fixed action covers, written by the model as one UPDATE or DELETE.

The fixed actions change only the LAST entry (correct_entry, delete_entry). A rider also says things like
"kal ki saari Zomato entries Swiggy ki thi", "15 tareekh wali petrol entry 300 ki thi" or "chai wale saare
kharche hata do". For those the model writes one statement, and it is handled in four guarded steps:

  1. dry run     the statement runs on a throwaway copy of this rider's entries (other riders' rows are not in
                 it), under an authorizer that refuses schema changes, PRAGMA and ATTACH; a new row is refused.
  2. diff        what it would change, row by row (id, before, after). The statement itself is then dropped:
                 the real database never runs SQL the model wrote.
  3. validate    each changed row must still be a valid entry (amount, type, category, app, date), at most
                 MAX_ROWS rows, at least one. Amounts must be ones the rider said (the usual number guard).
  4. confirm     the rider hears exactly what will change; only on "yes" is the diff applied, by id and user,
                 all or nothing, and only if those rows are still as they were when proposed.
"""
import logging
import re
import sqlite3
from datetime import date

from . import validate
from .registry import Context

log = logging.getLogger("munshi.data_change")
MAX_ROWS = 20
MAX_SQL_CHARS = 2000
EDITABLE = ("type", "amount", "category", "platform", "occurred_on")
_COLUMNS = ("id", *EDITABLE, "area", "shift")
_STATEMENT = re.compile(r"^(update\s+transactions\s+set\s|delete\s+from\s+transactions\s+where\s)", re.IGNORECASE)
_NOW_LITERAL = re.compile(r"'\s*(?:now|today)\s*(?:\(\s*\))?\s*'", re.IGNORECASE)    # also 'today()' quoted:
# live, date('today()', '-1 day') is NULL in SQLite and a change to yesterday's entries matched nothing
_MONTH_LITERAL = re.compile(r"'\s*month_start\s*\(\s*\)\s*'", re.IGNORECASE)


class ChangeError(ValueError):
    """The change was refused. The message is for the log and the model's repair, never for the rider."""


# Finale day: on the Space every change was refused "not authorized", even "UPDATE transactions SET amount = 650
# WHERE ...", while the same statement passed here and in the live eval: that SQLite build reports an UPDATE with
# actions a narrow allow-list did not expect. The copy is a throwaway in-memory database holding only this rider's
# rows, and only the diff of the editable columns is ever applied (by id and user, after a yes), so the authorizer
# now refuses only what could reach outside the copy or change its shape.
_DENIED = {sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH, sqlite3.SQLITE_PRAGMA, sqlite3.SQLITE_CREATE_TABLE,
           sqlite3.SQLITE_DROP_TABLE, sqlite3.SQLITE_ALTER_TABLE, sqlite3.SQLITE_CREATE_TRIGGER,
           sqlite3.SQLITE_CREATE_VIEW, sqlite3.SQLITE_CREATE_INDEX,
           sqlite3.SQLITE_CREATE_TEMP_TABLE, sqlite3.SQLITE_CREATE_TEMP_TRIGGER, sqlite3.SQLITE_CREATE_TEMP_VIEW,
           sqlite3.SQLITE_CREATE_VTABLE, sqlite3.SQLITE_DROP_VTABLE}


def _authorizer(action, arg1, arg2, dbname, source):
    if action in _DENIED:
        log.warning("change dry run: refused SQLite action %s (%s, %s)", action, arg1, arg2)
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK     # the copy has one table; a new row is refused by the diff below


# Read-only columns the copy also has, so a statement that names them still runs: live, "change yesterday's
# Zomato income to 650" came as ... WHERE user_id = .. / ORDER BY created_at, the copy had no such column, and
# the rider heard "I could not make that change safely".
_EXTRA = ("user_id", "created_at", "source")
_PLACEHOLDER = re.compile(r"(?<![\w'])(:user_id|:user|\?)(?![\w'])")


def _rows(conn, user_id: str, extra: bool = False) -> dict[int, dict]:
    cols = _COLUMNS + (_EXTRA if extra else ())
    cur = conn.execute(f"SELECT {', '.join(cols)} FROM transactions WHERE user_id = ?", (user_id,))
    out = {}
    for r in cur.fetchall():
        row = {c: r[i] for i, c in enumerate(cols)}
        if extra and row.get("created_at") is not None:
            row["created_at"] = str(row["created_at"])
        row["amount"] = float(row["amount"])
        row["occurred_on"] = str(row["occurred_on"])[:10]
        out[int(row["id"])] = row
    return out


def dry_run(ctx: Context, sql: str) -> list[dict]:
    """What the statement would change: [{"id", "before", "after"}], `after` None for a deletion."""
    sql = (sql or "").strip().rstrip(";").strip()
    if not sql or len(sql) > MAX_SQL_CHARS:
        raise ChangeError("empty or too long")
    if not _STATEMENT.match(sql):
        raise ChangeError("only UPDATE transactions SET ... WHERE ... or DELETE FROM transactions WHERE ...")
    if sql.lower().startswith("update") and not re.search(r"\swhere\s", sql, re.IGNORECASE):
        raise ChangeError("an UPDATE needs a WHERE: say which entries")
    sql = _NOW_LITERAL.sub(f"'{ctx.today.isoformat()}'", sql)
    sql = _MONTH_LITERAL.sub(f"'{ctx.today.replace(day=1).isoformat()}'", sql)
    sql = _PLACEHOLDER.sub("'" + ctx.user_id.replace("'", "''") + "'", sql)   # "user_id = :user" is this rider
    before = _rows(ctx.conn, ctx.user_id, extra=True)
    cols = _COLUMNS + _EXTRA
    box = sqlite3.connect(":memory:")
    try:
        box.execute(f"CREATE TABLE transactions ({', '.join(cols)})")
        box.executemany(f"INSERT INTO transactions VALUES ({', '.join('?' * len(cols))})",
                        [tuple(r[c] for c in cols) for r in before.values()])
        box.create_function("today", 0, lambda: ctx.today.isoformat(), deterministic=True)
        box.create_function("month_start", 0, lambda: ctx.today.replace(day=1).isoformat(), deterministic=True)
        box.set_authorizer(_authorizer)
        box.execute(sql)        # one statement only: sqlite3 refuses a second
        box.set_authorizer(None)
        after = {int(r[0]): dict(zip(_COLUMNS, r))
                 for r in box.execute(f"SELECT {', '.join(_COLUMNS)} FROM transactions")}
    except (sqlite3.Error, sqlite3.Warning) as exc:
        raise ChangeError(f"{type(exc).__name__}: {exc}") from None
    finally:
        box.close()
    changes = []
    for tx_id, old in before.items():
        new = after.get(tx_id)
        if new is None:
            changes.append({"id": tx_id, "before": _entry(old), "after": None})
            continue
        new = {**new, "amount": float(new["amount"]) if new["amount"] is not None else None}
        if any(new[c] != old[c] for c in EDITABLE):
            changes.append({"id": tx_id, "before": _entry(old), "after": _entry(new)})
    if set(after) - set(before):
        raise ChangeError("a change may not add entries: new money is logged with log_entries")
    return changes


def _entry(row: dict) -> dict:
    return {c: row[c] for c in EDITABLE}


def check(changes: list[dict], today: date) -> None:
    """Every changed row must still be a valid entry. Raises ChangeError naming the first problem."""
    if not changes:
        raise ChangeError("no entry matched: nothing would change")
    if len(changes) > MAX_ROWS:
        raise ChangeError(f"{len(changes)} entries would change; at most {MAX_ROWS} at once")
    for ch in changes:
        new = ch["after"]
        if new is None:
            continue
        if new["type"] not in ("income", "expense", "saving"):
            raise ChangeError(f"type {new['type']!r} is not income, expense or saving")
        amount = new["amount"]
        if not isinstance(amount, (int, float)) or not (validate.MIN_AMOUNT <= amount <= validate.MAX_AMOUNT):
            raise ChangeError(f"amount {amount!r} is outside {validate.MIN_AMOUNT}-{validate.MAX_AMOUNT}")
        if new["category"] not in validate.ALL_CATEGORIES or validate.fit_category(new["type"], new["category"]) != new["category"]:
            raise ChangeError(f"category {new['category']!r} does not fit a {new['type']}")
        if new["platform"] is not None and new["platform"] not in validate.PLATFORMS:
            raise ChangeError(f"platform {new['platform']!r} is not one Munshi knows")
        try:
            day = date.fromisoformat(str(new["occurred_on"]))
        except ValueError:
            raise ChangeError(f"date {new['occurred_on']!r} is not a date") from None
        if day > today:
            raise ChangeError("a date in the future")


def apply(conn, user_id: str, changes: list[dict]) -> bool:
    """Apply a confirmed diff, all or nothing, only if every row is still as it was when proposed."""
    current = _rows(conn, user_id)
    if any(current.get(ch["id"]) is None or _entry(current[ch["id"]]) != ch["before"] for ch in changes):
        return False
    try:
        for ch in changes:
            if ch["after"] is None:
                conn.execute("DELETE FROM transactions WHERE id = ? AND user_id = ?", (ch["id"], user_id))
            else:
                fields = ch["after"]
                conn.execute(f"UPDATE transactions SET {', '.join(f'{c} = ?' for c in EDITABLE)} "
                             "WHERE id = ? AND user_id = ?", (*[fields[c] for c in EDITABLE], ch["id"], user_id))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return True


# ------------------------------------------------------------------ from the rider's own words
# Finale day: "Yesterday Zomato entry of 610 should be 650" was refused on the Space in English and Hindi, while the
# same words passed in the live eval. A change of ONE amount is common enough that it must not depend on the SQL
# the model wrote: when that statement fails, the entry is found from the rider's own words (app, day, the old
# amount) and only its amount changes. It is still read back and applied only after a yes.
_YESTERDAY = re.compile(r"(?i)\b(yesterday|kal|kall|kaal)\b|कल|काल|গতকাল|কাল|நேற்று|నిన్న|ನಿನ್ನೆ|ഇന്നലെ|ગઈકાલે|ਕੱਲ੍ਹ|ଗତକାଲି")
_DAY_BEFORE = re.compile(r"(?i)\b(day before yesterday|parso|parson)\b|परसों|परवा")
_TODAY = re.compile(r"(?i)\b(today|aaj|aj)\b|आज|আজ|இன்று|ఈరోజు|ಇಂದು|ഇന്ന്|આજે|ਅੱਜ|ଆଜି")
_AMOUNT = re.compile(r"(?<![\d.])\d+(?:\.\d+)?(?![\d.])")


def from_words(ctx: Context, text: str) -> list[dict]:
    """One entry's new amount, from what the rider said. [] when the words do not single out one entry."""
    from datetime import timedelta

    from app.text.normalize import canonical_platforms
    words = canonical_platforms(text or "")
    amounts = [float(a) for a in _AMOUNT.findall(words.replace(",", "")) if 0 < float(a) <= validate.MAX_AMOUNT]
    if not amounts:
        return []
    rows = list(_rows(ctx.conn, ctx.user_id).values())
    named = [p for p in validate.PLATFORMS if re.search(rf"(?i)\b{re.escape(p)}\b", words)]
    if named:
        rows = [r for r in rows if r["platform"] in named]
    day = (ctx.today - timedelta(days=2) if _DAY_BEFORE.search(words) else
           ctx.today - timedelta(days=1) if _YESTERDAY.search(words) else
           ctx.today if _TODAY.search(words) else None)
    if day is not None:
        rows = [r for r in rows if r["occurred_on"] == day.isoformat()]
    if not rows:
        return []
    old = [a for a in amounts if any(r["amount"] == a for r in rows)]
    new = [a for a in amounts if a not in old]
    if old and new:                                  # "610 should be 650": the entry of 610 becomes 650
        rows = [r for r in rows if r["amount"] == old[0]]
    elif not new or len(amounts) > 1:                # only amounts that are already saved, or two unknowns
        return []
    if not (named or day is not None or old):        # nothing says which entry
        return []
    if len(rows) > 1:
        incomes = [r for r in rows if r["type"] == "income"] if named else rows
        rows = incomes if len(incomes) == 1 else rows
    if len(rows) != 1:
        return []
    row = rows[0]
    return [{"id": row["id"], "before": _entry(row), "after": {**_entry(row), "amount": new[-1]}}]
