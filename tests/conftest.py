"""Keep tests hermetic: never use the developer's real .env settings or API key, never call real services."""
import pytest


@pytest.fixture(autouse=True)
def _isolated_env(monkeypatch):
    monkeypatch.setenv("STT_PROVIDER", "mock")
    monkeypatch.setenv("STT_FALLBACK", "none")
    monkeypatch.setenv("TTS_PROVIDER", "mock")
    monkeypatch.setenv("BRAIN", "none")
    monkeypatch.setenv("KNOWLEDGE", "off")             # knowledge tests switch it on with their own index
    monkeypatch.delenv("KNOWLEDGE_DB_PATH", raising=False)
    monkeypatch.delenv("KNOWLEDGE_EMBEDDINGS", raising=False)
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
