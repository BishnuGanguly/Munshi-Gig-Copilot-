"""The Postgres layer (app/core/pg.py). The first tests need no database; the rest run when
MUNSHI_TEST_DATABASE_URL names a throwaway Postgres database (as in CI). With it set, the whole suite also runs
on Postgres (see conftest.py)."""
import os
import uuid

import pytest

from app.config import get_settings
from app.core import db, pg, tools

TEST_PG = os.environ.get("MUNSHI_TEST_DATABASE_URL", "")
needs_pg = pytest.mark.skipif(not TEST_PG, reason="set MUNSHI_TEST_DATABASE_URL to a throwaway Postgres database")


# ---------------------------------------------------------------- no database needed
def test_both_databases_are_at_the_same_schema_version():
    """A schema change is a migration in BOTH lists, with the same number."""
    assert pg.SCHEMA_VERSION == db.SCHEMA_VERSION


def test_placeholders_are_translated_and_quoted_text_is_left_alone():
    assert pg.translate("SELECT * FROM t WHERE a = ? AND b = ?") == "SELECT * FROM t WHERE a = %s AND b = %s"
    assert pg.translate("SELECT '?' , x LIKE ?") == "SELECT '?' , x LIKE %s"
    assert pg.translate("SELECT 100 % 7, '50%'") == "SELECT 100 %% 7, '50%%'"


def test_rows_read_like_sqlite_rows():
    row = pg.Row((1, "Swiggy"), ("id", "platform"), {"id": 0, "platform": 1})
    assert row["platform"] == "Swiggy" and row[0] == 1 and dict(row) == {"id": 1, "platform": "Swiggy"}
    ident, name = row
    assert (ident, name) == (1, "Swiggy")


def test_values_come_back_as_sqlite_gave_them():
    from datetime import date, datetime, timezone
    from decimal import Decimal
    assert pg._plain(Decimal("1400.50")) == 1400.5
    assert pg._plain(date(2026, 12, 11)) == "2026-12-11"
    assert pg._plain(datetime(2026, 12, 11, 4, 30)) == "2026-12-11 04:30:00"
    assert pg._plain(datetime(2026, 12, 11, 4, 30, tzinfo=timezone.utc)) == "2026-12-11T04:30:00+00:00"


def test_database_url_wins_over_the_sqlite_path(monkeypatch):
    monkeypatch.setenv("DB_PATH", "data/x.db")
    monkeypatch.setenv("DATABASE_URL", "")
    assert get_settings().db_path == "data/x.db"
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@host/db")
    assert get_settings().db_path == "postgresql://u:p@host/db" and db.is_postgres(get_settings().db_path)


# ---------------------------------------------------------------- a real Postgres
@pytest.fixture
def schema_url():
    """A fresh schema, reached through the app's own pooled db.connect(url)."""
    schema = "p_" + uuid.uuid4().hex[:12]
    admin = pg.connect_unpooled(TEST_PG)
    admin.raw.execute(f"CREATE SCHEMA {schema}")
    sep = "&" if "?" in TEST_PG else "?"
    yield f"{TEST_PG}{sep}options=-csearch_path%3D{schema}"
    admin.raw.execute(f"DROP SCHEMA {schema} CASCADE")
    admin.close()


@needs_pg
def test_migrations_apply_once_and_are_recorded(schema_url):
    conn = db.connect(schema_url)
    try:
        assert pg.applied_versions(conn) == {v for v, _ in pg.MIGRATIONS}      # each one recorded
        assert pg.apply_migrations(conn) == []                 # a second start changes nothing
        tables = {r[0] for r in conn.execute("SELECT table_name FROM information_schema.tables "
                                             "WHERE table_schema = current_schema()")}
        assert {"users", "transactions", "messages", "pending", "targets", "presence", "schema_migrations"} <= tables
    finally:
        conn.close()


@needs_pg
def test_money_is_exact_and_every_entry_belongs_to_a_rider(schema_url):
    import psycopg
    conn = db.connect(schema_url)
    try:
        db.ensure_user(conn, "u")
        for _ in range(3):
            tools.add_transaction(conn, "u", "income", 0.1, "earnings", "Swiggy", "2026-12-11")
        assert conn.execute("SELECT SUM(amount) FROM transactions").fetchone()[0] == 0.3   # NUMERIC: no 0.30000000000000004
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            tools.add_transaction(conn, "nobody", "income", 100, "earnings", None, "2026-12-11")
    finally:
        conn.close()


@needs_pg
def test_a_failed_transaction_leaves_nothing_behind(schema_url):
    conn = db.connect(schema_url)
    try:
        db.ensure_user(conn, "u")
        with pytest.raises(RuntimeError):
            with conn:
                tools.add_transaction(conn, "u", "income", 500, "earnings", None, "2026-12-11")
                raise RuntimeError("something failed half way")
        assert conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 0
    finally:
        conn.close()


@needs_pg
def test_connections_go_back_to_the_pool(schema_url):
    first = db.connect(schema_url)
    first.close()
    pool = pg._pools[schema_url]
    for _ in range(20):                                       # far more than the pool's size: each is returned
        c = db.connect(schema_url, migrate=False)
        assert pg.round_trip_ms(c) >= 0
        c.close()
    assert pool.get_stats()["pool_size"] <= pool.max_size


@needs_pg
def test_a_sqlite_book_is_copied_whole_and_new_rows_continue_after_it(tmp_path):
    import importlib.util
    from datetime import datetime
    from app.core.dates import IST
    spec = importlib.util.spec_from_file_location("copy_to_postgres", pg.__file__.replace(
        "app/core/pg.py", "scripts/copy_to_postgres.py"))
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)

    lite = str(tmp_path / "book.db")
    src = db.connect(lite)
    db.ensure_user(src, "u")
    tools.add_transaction(src, "u", "income", 1400, "earnings", "Swiggy", "2026-12-10", "Koramangala", "Dinner")
    tools.add_transaction(src, "ghost", "expense", 250, "fuel", None, "2026-12-10")   # SQLite allowed a missing rider
    tools.set_target(src, "u", 1500, datetime(2026, 12, 1).date())
    tools.set_pending(src, "u", {"action": "set_target", "amount": 1600}, datetime(2026, 12, 11, 9, 0, tzinfo=IST))
    db.log_message(src, "u", transcript="aaj 1400", reply_english="Saved.")
    src.close()

    schema = "c_" + uuid.uuid4().hex[:12]
    dst = pg.connect_unpooled(TEST_PG, configure=lambda raw: (
        raw.execute(f"CREATE SCHEMA {schema}"), raw.execute(f"SET search_path TO {schema}")))
    try:
        counts = script.copy(lite, TEST_PG, out=lambda *_: None, target=dst)
        assert counts["transactions"] == 2 and counts["messages"] == 1
        row = dst.execute("SELECT amount, occurred_on, area, shift FROM transactions WHERE user_id = 'u'").fetchone()
        assert tuple(row) == (1400.0, "2026-12-10", "Koramangala", "Dinner")
        assert tools.get_pending(dst, "u", datetime(2026, 12, 11, 9, 5, tzinfo=IST))["amount"] == 1600
        assert tools.get_target(dst, "u", datetime(2026, 12, 11).date()) == 1500
        new_id = tools.add_transaction(dst, "u", "income", 10, "earnings", None, "2026-12-11")
        assert new_id > max(r[0] for r in dst.execute("SELECT id FROM transactions WHERE amount <> 10"))
        with pytest.raises(SystemExit):                              # never twice into the same database
            script.copy(lite, TEST_PG, out=lambda *_: None, target=dst)
    finally:
        dst.raw.execute(f"DROP SCHEMA {schema} CASCADE")
        dst.close()


def _wipe_script():
    import importlib.util
    spec = importlib.util.spec_from_file_location("wipe_postgres", pg.__file__.replace(
        "app/core/pg.py", "scripts/wipe_postgres.py"))
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    return script


@needs_pg
@pytest.mark.parametrize("mode", ["data", "everything"])
def test_the_wipe_empties_or_drops_every_table_and_the_app_starts_again(mode):
    script = _wipe_script()
    schema = "w_" + uuid.uuid4().hex[:12]
    conn = pg.connect_unpooled(TEST_PG, configure=lambda raw: (
        raw.execute(f"CREATE SCHEMA {schema}"), raw.execute(f"SET search_path TO {schema}")))
    try:
        pg.apply_migrations(conn)
        db.ensure_user(conn, "rider-20261212-143005-k3")
        tools.add_transaction(conn, "rider-20261212-143005-k3", "income", 1400, "earnings", "Swiggy", "2026-12-10")
        before = script.tables(conn)

        counts = script.wipe(conn, mode, dry_run=True, out=lambda *_: None)      # a dry run changes nothing
        assert counts["transactions"] == 1 and counts["users"] == 1
        assert conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 1

        script.wipe(conn, mode, out=lambda *_: None)
        if mode == "data":
            assert script.tables(conn) == before
            assert all(conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] == 0
                       for t in before if t != "schema_migrations")
            assert pg.applied_versions(conn)                                   # the history is kept
        else:
            assert script.tables(conn) == []
            pg.apply_migrations(conn)                                          # what the app does as it starts
            assert script.tables(conn) == before
        db.ensure_user(conn, "u")                                              # ids start again from 1
        assert tools.add_transaction(conn, "u", "income", 10, "earnings", None, "2026-12-11") == 1
    finally:
        conn.raw.execute(f"DROP SCHEMA {schema} CASCADE")
        conn.close()


def test_the_wipe_refuses_without_a_postgres_url(monkeypatch, capsys):
    monkeypatch.setenv("DATABASE_URL", "data/munshi.db")
    assert _wipe_script().main(["--mode", "data", "--yes"]) == 2
    assert "Nothing done" in capsys.readouterr().out
