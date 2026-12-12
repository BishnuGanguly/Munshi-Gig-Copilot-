"""Wipe the riders' data in PostgreSQL. Run by hand or by the "Wipe Postgres" GitHub Action.

    uv run python scripts/wipe_postgres.py --mode data --yes          # DATABASE_URL from the environment or .env
    uv run python scripts/wipe_postgres.py --mode everything --yes

Two modes:

  data        empty every table and restart the id counters; the tables and the migration history stay.
              The running app keeps working, with empty books.
  everything  drop every table, the migration history included. The app builds the schema again from
              scratch (all migrations) the next time it starts, so restart it afterwards. Use this before a
              schema change that is easier to apply to an empty database than to migrate.

Only the tables in the connection's own schema are touched (normally `public`), whatever their names, so tables
added by later migrations are wiped too. It works in one transaction: all of it, or nothing. Without --yes it
only prints what it would do. The URL is never printed.
"""
import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import get_settings  # noqa: E402  (loads .env)
from app.core import db, pg  # noqa: E402

MODES = ("data", "everything")


def tables(conn) -> list[str]:
    rows = conn.execute("SELECT table_name FROM information_schema.tables "
                        "WHERE table_schema = current_schema() AND table_type = 'BASE TABLE' ORDER BY table_name")
    return [r[0] for r in rows]


def wipe(conn, mode: str, dry_run: bool = False, out=print) -> dict:
    """Returns {table: rows it held}. `conn` is an open Postgres connection."""
    if mode not in MODES:
        raise ValueError(f"mode must be one of {', '.join(MODES)}")
    names = tables(conn)
    counts = {t: conn.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in names}
    for t, n in counts.items():
        out(f"  {t:<18} {n} rows")
    if not names:
        out("no tables: nothing to wipe")
        return counts
    quoted = ", ".join(f'"{t}"' for t in names)
    if dry_run:
        out(f"dry run: would {'empty' if mode == 'data' else 'drop'} {len(names)} tables (add --yes to do it)")
        return counts
    with conn:                                           # one transaction
        if mode == "data":
            keep = [t for t in names if t != "schema_migrations"]
            if keep:
                conn.execute("TRUNCATE " + ", ".join(f'"{t}"' for t in keep) + " RESTART IDENTITY CASCADE")
            out(f"emptied {len(keep)} tables; the schema and its migration history are kept")
        else:
            conn.execute(f"DROP TABLE {quoted} CASCADE")
            out(f"dropped {len(names)} tables; the app recreates them when it next starts (restart it)")
    return counts


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mode", choices=MODES, required=True)
    ap.add_argument("--yes", action="store_true", help="really wipe (without it: print what would happen)")
    args = ap.parse_args(argv)
    get_settings()
    url = os.getenv("DATABASE_URL", "").strip()
    if not db.is_postgres(url):
        print("Set DATABASE_URL to the Postgres URL (postgresql://...). Nothing done.")
        return 2
    conn = pg.connect_unpooled(url)
    try:
        wipe(conn, args.mode, dry_run=not args.yes)
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
