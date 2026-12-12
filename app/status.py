"""What is configured, for the key banner on the web page. Reports booleans and provider names only:
never a key, a URL with credentials, or any part of a secret."""
import importlib.util
import os

from app.llm import get_provider
from app.llm.openai_compat import OpenAICompatProvider


def _provider_ready(p) -> bool:
    if isinstance(p, OpenAICompatProvider):
        return p.auth == "none" or bool(p.api_key)
    return False


def model_status() -> dict:
    provider = get_provider()
    if provider is None:
        return {"provider": "none", "ready": False,
                "message": "Model not configured (BRAIN=none): messages cannot be understood."}
    if _provider_ready(provider):
        return {"provider": provider.name, "ready": True, "message": f"Model: {provider.name}."}
    return {"provider": provider.name, "ready": False,
            "message": f"Model key not set for {provider.name}: messages cannot be understood."}


def _service(kind: str, env: str) -> dict:
    name = os.getenv(env, "mock")
    if name == "sarvam":
        if os.getenv("SARVAM_API_KEY"):
            return {"provider": "sarvam", "ready": True, "message": f"{kind}: Sarvam."}
        return {"provider": "sarvam", "ready": False, "message": f"{kind}: Sarvam key not set."}
    if name == "faster_whisper":
        ok = importlib.util.find_spec("faster_whisper") is not None
        return {"provider": name, "ready": ok,
                "message": f"{kind}: offline faster-whisper." if ok else f"{kind}: faster-whisper is not installed."}
    return {"provider": name, "ready": False, "message": {
        "Speech-to-text": "Speech-to-text key not set: voice notes go to a mock that always hears one fixed sentence.",
        "Voice replies": "Voice key not set: spoken replies are a test beep."}[kind]}


def status() -> dict:
    # DEMO_NOTICE: a line shown at the top of the page on a public demo. Without a permanent database the page
    # also says that the data resets.
    from app.core.demo_data import enabled as sample_data_on
    database = database_status()
    notice = os.getenv("DEMO_NOTICE", "").strip()
    if notice and not database["permanent"]:
        notice += " Data resets when the app restarts."
    return {"notice": notice or None,
            "sample_data": sample_data_on(),
            "database": database,
            "model": model_status(),
            "speech_to_text": _service("Speech-to-text", "STT_PROVIDER"),
            "voice": _service("Voice replies", "TTS_PROVIDER"),
            "knowledge": knowledge_status(),
            "maps": maps_status()}


def maps_status() -> dict:
    """Whether "how far is X" questions can be answered (a Geoapify key is set). Never the key itself."""
    if os.getenv("GEOAPIFY_API_KEY", "").strip():
        return {"provider": "geoapify", "ready": True, "message": "Places: Geoapify."}
    return {"provider": "none", "ready": False, "message": "Places: GEOAPIFY_API_KEY not set (\"how far\" questions off)."}


def database_status() -> dict:
    """Which database holds the riders' books, whether it survives a restart, and (Postgres) how long one query
    takes to reach it: every message runs a few dozen, so this is the number to watch. Never the URL."""
    from app.config import get_settings
    from app.core import db, pg
    path = get_settings().db_path
    if not db.is_postgres(path):
        return {"kind": "sqlite", "permanent": False,
                "message": "Database: SQLite on this server's disk; it is lost when the app is redeployed."}
    try:
        conn = db.connect(path, migrate=False)
        try:
            pg.round_trip_ms(conn)                     # the first query may wake a sleeping database
            ms = pg.round_trip_ms(conn)
        finally:
            conn.close()
    except Exception as exc:  # noqa: BLE001 - status must answer even when the database does not
        return {"kind": "postgres", "permanent": True, "ready": False,
                "message": f"Database: PostgreSQL, not reachable ({type(exc).__name__})."}
    return {"kind": "postgres", "permanent": True, "ready": True, "round_trip_ms": ms,
            "message": f"Database: PostgreSQL, {ms} ms per query."}


def knowledge_status() -> dict:
    from app import knowledge
    if not knowledge.enabled():
        return {"ready": False, "documents": 0, "message": "Knowledge base switched off (KNOWLEDGE=off)."}
    service = knowledge.get_service()
    if service is None:
        return {"ready": False, "documents": 0, "message": "Knowledge base could not start; see the server log."}
    return service.status()
