"""Storage: users, transactions, messages, pending (unconfirmed) actions, targets, presence.

Two databases, one set of queries:
  * SQLite: a file (DB_PATH, default data/munshi.db) or ":memory:". Local use and the test suite.
  * PostgreSQL: when DATABASE_URL (postgresql://...) is set. Production (Neon). See app/core/pg.py.

Queries are written once, in SQL both understand (ON CONFLICT upserts, RETURNING id). A schema change is a new
migration number in BOTH this file's MIGRATIONS and pg.MIGRATIONS.
"""
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import pg

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    last_language TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL REFERENCES users(id),
    type TEXT NOT NULL CHECK (type IN ('income','expense','saving')),
    amount REAL NOT NULL,
    category TEXT,
    platform TEXT,
    occurred_on TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL REFERENCES users(id),
    transcript TEXT,
    detected_language TEXT,
    normalized_text TEXT,
    reply_english TEXT,
    reply_user_language TEXT,
    latency_ms INTEGER,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS pending (
    user_id TEXT PRIMARY KEY REFERENCES users(id),
    payload TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def is_postgres(db_path: str | None) -> bool:
    return pg.is_url(db_path)


def connect(db_path: str, migrate: bool = True):
    """Open the database: a SQLite file or ":memory:", or a PostgreSQL URL. `migrate=False` is for the
    per-request connections the web app opens once the schema is known to be current (see app/main.py).
    Either way the connection has the sqlite3 API the app uses; `close()` returns a Postgres one to the pool."""
    if pg.is_url(db_path):
        return pg.connect(db_path, migrate)
    if db_path != ":memory:":
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, check_same_thread=False, timeout=10)
    conn.row_factory = sqlite3.Row
    if db_path != ":memory:":
        conn.execute("PRAGMA journal_mode=WAL")     # readers do not wait for a writer
    if migrate:
        conn.executescript(SCHEMA)
        _migrate(conn)
    return conn


def _m1_allow_saving(conn: sqlite3.Connection) -> None:
    """Databases made by Steps 1-3 only allow income/expense; rebuild the table to also allow 'saving'."""
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='transactions'").fetchone()
    if row and "'saving'" not in row["sql"]:
        conn.executescript("""
            ALTER TABLE transactions RENAME TO transactions_old;
            CREATE TABLE transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL REFERENCES users(id),
                type TEXT NOT NULL CHECK (type IN ('income','expense','saving')),
                amount REAL NOT NULL,
                category TEXT,
                platform TEXT,
                occurred_on TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );
            INSERT INTO transactions SELECT * FROM transactions_old;
            DROP TABLE transactions_old;
        """)


def _m2_targets(conn: sqlite3.Connection) -> None:
    """Daily income targets with history: a past day is judged against the target in force on that day."""
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS targets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL REFERENCES users(id),
            amount REAL NOT NULL,
            effective_from TEXT NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_targets_user ON targets (user_id, effective_from);
    """)


def _m3_message_audit(conn: sqlite3.Connection) -> None:
    """Record which intent and actions each message produced (audit trail and conversation context)."""
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(messages)")}
    if "intent" not in cols:
        conn.execute("ALTER TABLE messages ADD COLUMN intent TEXT")
    if "actions_json" not in cols:
        conn.execute("ALTER TABLE messages ADD COLUMN actions_json TEXT")


def _m4_rename_english_text(conn: sqlite3.Connection) -> None:
    """`messages.english_text` dates from the translate-to-English pipeline. Nothing is translated now:
    the column holds the normalised transcript the model was given, so give it that name."""
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(messages)")}
    if "english_text" in cols and "normalized_text" not in cols:
        conn.execute("ALTER TABLE messages RENAME COLUMN english_text TO normalized_text")
    elif "normalized_text" not in cols:
        conn.execute("ALTER TABLE messages ADD COLUMN normalized_text TEXT")


def _m5_transaction_index(conn: sqlite3.Connection) -> None:
    """Every summary filters one rider's entries by date."""
    conn.execute("CREATE INDEX IF NOT EXISTS idx_transactions_user_day ON transactions (user_id, occurred_on)")


def _m6_sample_data_source(conn: sqlite3.Connection) -> None:
    """Tag rows that are sample data (`source = 'demo'`), so they can be cleared without touching anything the
    rider logged. NULL means the rider's own entry."""
    for table in ("transactions", "targets"):
        cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
        if cols and "source" not in cols:          # no columns: the table does not exist in this database
            conn.execute(f"ALTER TABLE {table} ADD COLUMN source TEXT")


def _m7_user_region(conn: sqlite3.Connection) -> None:
    """The rider's state (an id from app/knowledge/regions.py), so state-specific answers fit where they work."""
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)")}
    if "region" not in cols:
        conn.execute("ALTER TABLE users ADD COLUMN region TEXT")


def _m8_presence(conn: sqlite3.Connection) -> None:
    """Where and when the rider used Munshi, from the app (see app/core/presence.py)."""
    from .presence import SCHEMA as PRESENCE_SCHEMA
    conn.executescript(PRESENCE_SCHEMA)


def _m9_entry_area_shift(conn: sqlite3.Connection) -> None:
    """Where (area) and in which shift an entry was logged, taken from the app, for insights by area and shift."""
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(transactions)")}
    for col in ("area", "shift"):
        if col not in cols:
            conn.execute(f"ALTER TABLE transactions ADD COLUMN {col} TEXT")


def _m10_user_profile(conn: sqlite3.Connection) -> None:
    """What a rider said when signing up by voice (app/core/registration.py): their name, city and apps."""
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)")}
    for col in ("name", "city", "platforms"):
        if col not in cols:
            conn.execute(f"ALTER TABLE users ADD COLUMN {col} TEXT")


# Append new migrations here with the next number. Never edit or reorder old ones.
MIGRATIONS = [(1, _m1_allow_saving), (2, _m2_targets), (3, _m3_message_audit),
              (4, _m4_rename_english_text), (5, _m5_transaction_index),
              (6, _m6_sample_data_source), (7, _m7_user_region),
              (8, _m8_presence), (9, _m9_entry_area_shift),
              (10, _m10_user_profile)]
SCHEMA_VERSION = MIGRATIONS[-1][0]


def _migrate(conn: sqlite3.Connection) -> None:
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    for number, fn in MIGRATIONS:
        if number > version:
            fn(conn)
            conn.execute(f"PRAGMA user_version = {number}")
            conn.commit()


def ensure_user(conn: sqlite3.Connection, user_id: str) -> bool:
    """Create the user if they are new. Returns True when they were just created."""
    created = conn.execute("INSERT INTO users (id) VALUES (?) ON CONFLICT (id) DO NOTHING", (user_id,)).rowcount > 0
    conn.commit()
    return created


def log_message(conn: sqlite3.Connection, user_id: str, **fields) -> int:
    """Record one exchange. Returns its id (the web page asks for the reply's voice by it)."""
    row = conn.execute(
        """INSERT INTO messages (user_id, transcript, detected_language, normalized_text,
           reply_english, reply_user_language, latency_ms, intent, actions_json) VALUES (?,?,?,?,?,?,?,?,?)
           RETURNING id""",
        (user_id, fields.get("transcript"), fields.get("detected_language"), fields.get("normalized_text"),
         fields.get("reply_english"), fields.get("reply_user_language"), fields.get("latency_ms"),
         fields.get("intent"), fields.get("actions_json")),
    ).fetchone()
    conn.commit()
    return row[0]


def set_profile(conn: sqlite3.Connection, user_id: str, name: str | None, city: str | None,
                platforms: list[str]) -> None:
    import json
    conn.execute("UPDATE users SET name = ?, city = ?, platforms = ? WHERE id = ?",
                 (name, city, json.dumps(platforms), user_id))
    conn.commit()


def get_profile(conn: sqlite3.Connection, user_id: str) -> dict | None:
    """{name, city, platforms} for a rider who signed up by voice; None for anyone else."""
    import json
    row = conn.execute("SELECT name, city, platforms FROM users WHERE id = ?", (user_id,)).fetchone()
    if not row or not row["city"]:
        return None
    try:
        apps = json.loads(row["platforms"] or "[]")
    except ValueError:
        apps = []
    return {"name": row["name"], "city": row["city"], "platforms": apps if isinstance(apps, list) else []}


def get_region(conn: sqlite3.Connection, user_id: str) -> str | None:
    row = conn.execute("SELECT region FROM users WHERE id = ?", (user_id,)).fetchone()
    return row["region"] if row else None


def set_region(conn: sqlite3.Connection, user_id: str, region: str | None) -> None:
    conn.execute("UPDATE users SET region = ? WHERE id = ?", (region, user_id))
    conn.commit()


def recent_exchanges(conn: sqlite3.Connection, user_id: str, n: int = 2, within_minutes: int = 10) -> list[dict]:
    """The rider's last n exchanges from the last few minutes, oldest first, with what they heard back."""
    # created_at is UTC "YYYY-MM-DD HH:MM:SS" in both databases (text in SQLite, a timestamp in Postgres).
    since = (datetime.now(timezone.utc) - timedelta(minutes=within_minutes)).strftime("%Y-%m-%d %H:%M:%S")
    rows = conn.execute(
        "SELECT normalized_text, reply_user_language, reply_english, intent FROM messages "
        "WHERE user_id = ? AND created_at >= ? ORDER BY id DESC LIMIT ?",
        (user_id, since, n)).fetchall()
    return [dict(r) for r in reversed(rows)]


def recent_turns(conn: sqlite3.Connection, user_id: str, n: int = 6, within_minutes: int | None = None) -> list[dict]:
    """The user's last n exchanges, oldest first, of every kind (money, questions, small talk): the conversation
    the model reads the new message in. With `within_minutes`, only exchanges that recent: yesterday's chat is
    not something the rider "just said"."""
    sql = ("SELECT normalized_text, reply_english, reply_user_language, intent, actions_json, created_at "
           "FROM messages WHERE user_id = ?")
    params: list = [user_id]
    if within_minutes is not None:
        sql += " AND created_at >= ?"
        params.append((datetime.now(timezone.utc) - timedelta(minutes=within_minutes)).strftime("%Y-%m-%d %H:%M:%S"))
    rows = conn.execute(sql + " ORDER BY id DESC LIMIT ?", (*params, n)).fetchall()
    return [dict(r) for r in reversed(rows)]
