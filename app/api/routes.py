from contextlib import contextmanager
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import HTMLResponse

from app import pipeline
from app.core import db, demo_data
from app.core.dates import now_ist
from app.limits import visitor_of
from app.status import status as service_status
from app.audio import to_voice_note
from app.tts import get_tts
from app.tts.service import TTS_LANGUAGES
from app.errors import ServiceUnavailableError

router = APIRouter()
INDEX_HTML = (Path(__file__).resolve().parent.parent / "web" / "index.html").read_text(encoding="utf-8")


@router.get("/", response_class=HTMLResponse, include_in_schema=False)
def index() -> HTMLResponse:
    """The app's main screen: talk or type to Munshi, read and hear the reply."""
    return HTMLResponse(INDEX_HTML)


@router.get("/status")
def status() -> dict:
    """Which services are configured, for the key banner. Never contains a secret."""
    return service_status()


@router.get("/health")
def health() -> dict:
    return {"status": "ok"}


@contextmanager
def request_db(app):
    """A connection for one request. A file database gets a fresh connection per request (SQLite in WAL mode
    lets them run side by side); an in-memory one exists only on its single connection, so requests take
    turns on it - that is only ever the test suite."""
    if app.state.db_path == ":memory:":
        with app.state.db_lock:
            yield app.state.db
        return
    conn = db.connect(app.state.db_path, migrate=False)
    try:
        yield conn
    finally:
        conn.close()


# A plain `def`, not `async def`: the pipeline makes blocking network calls (speech, model, voice), and FastAPI
# runs a plain function in its thread pool. Inside an `async def` those calls would stall every other request.
@router.post("/process")
def process(
    request: Request,
    user_id: str = Form(...),
    text: str | None = Form(None),
    audio: UploadFile | None = File(None),
    voice: str = Form("auto"),
) -> dict:
    blocked = request.app.state.limiter.check(visitor_of(request))
    if blocked:
        raise HTTPException(status_code=429, detail=blocked)
    raw = audio.file.read() if audio is not None else None
    try:
        with request_db(request.app) as conn:
            result = pipeline.process(conn, user_id, audio=raw,
                                      filename=audio.filename if audio else None, text=text, voice=voice)
    except ValueError as exc:  # AudioError / UnclearAudioError are ValueErrors
        raise HTTPException(status_code=400, detail=str(exc))
    except ServiceUnavailableError as exc:
        raise HTTPException(status_code=502, detail=f"A speech service is unavailable: {exc}")
    return result.to_dict()


@router.post("/demo/start")
def demo_start(request: Request, user_id: str = Form(...)) -> dict:
    """Called by the page on load: with DEMO_DATA on, a new rider's book is filled with sample entries.
    Counted against the demo limits only when a new book is made."""
    if not demo_data.enabled():
        return {"enabled": False, "sample": False, "added": 0}
    with request_db(request.app) as conn:
        new = conn.execute("SELECT 1 FROM users WHERE id = ?", (user_id,)).fetchone() is None
        if new:
            blocked = request.app.state.limiter.check(visitor_of(request))
            if blocked:
                raise HTTPException(status_code=429, detail=blocked)
        added = demo_data.for_new_user(conn, user_id, db.ensure_user(conn, user_id), now_ist().date())
        return {"enabled": True, "sample": demo_data.has_sample(conn, user_id), "added": added,
                "days": demo_data.profile_from_env().days}


@router.post("/demo/clear")
def demo_clear(request: Request, user_id: str = Form(...)) -> dict:
    """Remove a rider's sample entries; what they logged themselves stays."""
    with request_db(request.app) as conn:
        return {"removed": demo_data.clear(conn, user_id)}


@router.post("/speak")
def speak(request: Request, text: str = Form(...), language: str = Form("en-IN")) -> Response:
    """Turn text into a voice note (OGG/Opus) with the configured TTS provider. For testing voices."""
    blocked = request.app.state.limiter.check(visitor_of(request))
    if blocked:
        raise HTTPException(status_code=429, detail=blocked)
    if language not in TTS_LANGUAGES:
        raise HTTPException(status_code=400, detail=f"language must be one of {', '.join(sorted(TTS_LANGUAGES))}")
    try:
        ogg = to_voice_note(get_tts().synthesize(text, language))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except ServiceUnavailableError as exc:
        raise HTTPException(status_code=502, detail=f"Voice service unavailable: {exc}")
    return Response(content=ogg, media_type="audio/ogg")
