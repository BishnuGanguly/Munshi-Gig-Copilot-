"""Copy the riders' books from a SQLite file into PostgreSQL: a one-time move to the permanent database.

    uv run python scripts/copy_to_postgres.py --from data/munshi.db --dry-run     # counts only, nothing written
    uv run python scripts/copy_to_postgres.py --from data/munshi.db               # DATABASE_URL from .env

1. The SQLite file is first brought to the latest schema (its own migrations), so every column exists.
2. The Postgres schema is created if missing (its migrations).
3. Every table is copied in one transaction, parents before children (users before their entries), keeping the
   ids, so links between rows (a location's message_id) stay right. If anything fails, nothing is written.
4. Each id counter is moved past the copied ids, so the next new row does not collide with a copied one.

It refuses to copy into a database that already holds riders' data, so it cannot be run twice by mistake.
The SQLite file is only read.
"""
import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import get_settings  # noqa: E402  (loads .env)
from app.core import db, pg  # noqa: E402

# Parents first: a foreign key needs its rider to exist already.
TABLES = ["users", "transactions", "messages", "pending", "targets", "presence"]
WITH_IDS = ["transactions", "messages", "targets", "presence"]


def copy(sqlite_path: str, url: str, dry_run: bool = False, out=print, target=None) -> dict:
    """Returns {table: rows copied}. `target` is an open Postgres connection (tests); else one is opened."""
    src = db.connect(sqlite_path)                       # migrates the SQLite file to the latest version
    counts = {t: src.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in TABLES}
    for t, n in counts.items():
        out(f"  {t:<13} {n} rows")
    if dry_run:
        out("dry run: nothing written")
        return counts
    dst = target or pg.connect_unpooled(url)
    try:
        pg.apply_migrations(dst)
        if any(dst.execute(f"SELECT 1 FROM {t} LIMIT 1").fetchone() for t in TABLES):
            raise SystemExit("The Postgres database already has riders' data: nothing copied.")
        # SQLite never enforced that every entry's rider exists; Postgres does. Add any rider who is missing.
        known = {r[0] for r in src.execute("SELECT id FROM users")}
        orphans = sorted({r[0] for t in TABLES[1:] for r in src.execute(f"SELECT DISTINCT user_id FROM {t}")} - known)
        with dst:                                        # one transaction: all of it, or none of it
            if orphans:
                out(f"  adding {len(orphans)} rider(s) that had entries but no user row")
                dst.executemany("INSERT INTO users (id) VALUES (?)", [(u,) for u in orphans])
            for t in TABLES:
                cols = [r["name"] for r in src.execute(f"PRAGMA table_info({t})")]
                rows = [tuple(r) for r in src.execute(f"SELECT {', '.join(cols)} FROM {t}")]
                if rows:
                    dst.executemany(f"INSERT INTO {t} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                                    rows)
            for t in WITH_IDS:
                dst.execute(f"SELECT setval(pg_get_serial_sequence('{t}', 'id'), "
                            f"COALESCE((SELECT MAX(id) FROM {t}), 0) + 1, false)")
        out("copied: " + ", ".join(f"{t} {n}" for t, n in counts.items()))
    finally:
        if target is None:
            dst.close()
        src.close()
    return counts


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from", dest="source", default=os.getenv("DB_PATH", "data/munshi.db"), help="the SQLite file")
    ap.add_argument("--dry-run", action="store_true", help="print the row counts only")
    args = ap.parse_args(argv)
    get_settings()
    url = os.getenv("DATABASE_URL", "")
    if not Path(args.source).is_file():
        print(f"No SQLite file at {args.source}")
        return 2
    if not args.dry_run and not db.is_postgres(url):
        print("Set DATABASE_URL (postgresql://...) in .env first.")
        return 2
    copy(args.source, url, args.dry_run)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
