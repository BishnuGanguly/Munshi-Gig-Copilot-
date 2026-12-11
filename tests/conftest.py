"""Keep tests hermetic: never use the developer's real .env settings or API key, never call real services.

Postgres: set MUNSHI_TEST_DATABASE_URL (a throwaway database) and the WHOLE suite runs on Postgres instead of
SQLite. Every `db.connect(":memory:")` then gets a fresh, empty Postgres schema of its own, dropped after the test,
just as each in-memory SQLite database starts empty. Tests that inspect SQLite itself are marked `sqlite_only`.
"""
import os
import uuid

import pytest

# Never the production database, whatever .env says. (Set before app.config loads .env, which does not override.)
os.environ["DATABASE_URL"] = ""
TEST_PG = os.environ.get("MUNSHI_TEST_DATABASE_URL", "")


def pytest_configure(config):
    config.addinivalue_line("markers", "sqlite_only: inspects SQLite itself (PRAGMAs, its migration history)")


def pytest_collection_modifyitems(config, items):
    if TEST_PG:
        skip = pytest.mark.skip(reason="SQLite-specific; the suite is running on Postgres")
        for item in items:
            if "sqlite_only" in item.keywords:
                item.add_marker(skip)


@pytest.fixture(autouse=True)
def _postgres_instead_of_memory(monkeypatch):
    """With MUNSHI_TEST_DATABASE_URL set: ":memory:" means a fresh Postgres schema for this test."""
    if not TEST_PG:
        yield
        return
    from app.core import db, pg
    real_connect, opened = db.connect, []

    def connect(path, migrate=True):
        if path != ":memory:":
            return real_connect(path, migrate)
        schema = "t_" + uuid.uuid4().hex[:12]
        conn = pg.connect_unpooled(TEST_PG, configure=lambda raw: (
            raw.execute(f"CREATE SCHEMA {schema}"), raw.execute(f"SET search_path TO {schema}")))
        pg.apply_migrations(conn)
        opened.append((conn, schema))
        return conn

    monkeypatch.setattr(db, "connect", connect)
    yield
    if opened:
        admin = pg.connect_unpooled(TEST_PG)          # the test may have closed its own connection already
        try:
            for conn, schema in opened:
                conn.close()
                admin.raw.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        finally:
            admin.close()


@pytest.fixture(autouse=True)
def _isolated_env(monkeypatch):
    monkeypatch.setenv("STT_PROVIDER", "mock")
    monkeypatch.setenv("STT_FALLBACK", "none")
    monkeypatch.setenv("TTS_PROVIDER", "mock")
    monkeypatch.setenv("BRAIN", "none")
    monkeypatch.setenv("KNOWLEDGE", "off")             # knowledge tests switch it on with their own index
    monkeypatch.delenv("KNOWLEDGE_DB_PATH", raising=False)
    monkeypatch.delenv("BRAIN_MODEL", raising=False)
    monkeypatch.delenv("BRAIN_RENDER_MODEL", raising=False)
    monkeypatch.delenv("SARVAM_TTS_MODEL", raising=False)
    monkeypatch.delenv("SARVAM_TTS_SPEAKER", raising=False)
    monkeypatch.delenv("VOICE_MAX_CHARS", raising=False)
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    monkeypatch.delenv("SARVAM_LANGUAGE_CODE", raising=False)
    monkeypatch.delenv("SARVAM_MODEL", raising=False)
    monkeypatch.delenv("FFMPEG_BIN", raising=False)
    for name in ("BRAIN_MAX_TOKENS_CHOOSE", "BRAIN_MAX_TOKENS_REPLY", "BRAIN_TIMEOUT"):
        monkeypatch.delenv(name, raising=False)
    for name in ("DEMO_MAX_PER_HOUR", "DEMO_MAX_PER_DAY", "DEMO_NOTICE", "DEMO_DATA", "DEMO_DATA_DAYS",
                 "DEMO_DATA_TARGET", "DEMO_DATA_PROFILE"):
        monkeypatch.delenv(name, raising=False)
