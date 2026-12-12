from contextlib import contextmanager
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import HTMLResponse

from app import pipeline
from app.core import db, demo_data, presence, registration
from app.core.dates import now_ist
from app.limits import SAMPLES, visitor_of
from app.status import status as service_status
from app.audio import to_voice_note
from app.tts import get_tts
from app.tts.service import TTS_LANGUAGES, speak as speak_reply
from app.core.brain import voice_language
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
    lat: str | None = Form(None),
    lon: str | None = Form(None),
    accuracy_m: str | None = Form(None),
    fix_time: str | None = Form(None),
    device_time: str | None = Form(None),
    device_tz: str | None = Form(None),
) -> dict:
    """One message in, one reply out. Besides the message, the app may send what it knows without being told:
    the phone's location (only if the rider turned sharing on) and its clock. See app/core/presence.py."""
    blocked = request.app.state.limiter.check(visitor_of(request))
    if blocked:
        raise HTTPException(status_code=429, detail=blocked)
    raw = audio.file.read() if audio is not None else None
    try:
        with request_db(request.app) as conn:
            result = pipeline.process(conn, user_id, audio=raw,
                                      filename=audio.filename if audio else None, text=text, voice=voice,
                                      location={"lat": lat, "lon": lon, "accuracy_m": accuracy_m,
                                                "fix_time": fix_time},
                                      device_time=device_time, device_tz=device_tz)
    except ValueError as exc:  # AudioError / UnclearAudioError are ValueErrors
        raise HTTPException(status_code=400, detail=str(exc))
    except ServiceUnavailableError as exc:
        raise HTTPException(status_code=502, detail=f"A speech service is unavailable: {exc}")
    return result.to_dict()


VOICE_CACHE_SIZE = 200
VOICE_MEDIA = {"ogg": "audio/ogg", "mp3": "audio/mpeg"}


@router.post("/voice")
def voice(request: Request, user_id: str = Form(...), message_id: int = Form(...),
          format: str = Form("ogg")) -> Response:
    """The voice note for a reply Munshi already gave this rider. The page shows the text reply first and asks
    for its voice here, so the rider reads the answer while the voice is being made.

    Only a logged reply, and only the rider's own: this cannot be used to voice arbitrary text. Not counted
    against the demo limits (the message itself was), and cached, so replaying costs nothing."""
    if format not in VOICE_MEDIA:
        raise HTTPException(status_code=400, detail=f"format must be one of {', '.join(VOICE_MEDIA)}")
    cache = request.app.state.voice_cache
    key = (user_id, message_id, format)
    if key in cache:
        cache.move_to_end(key)
        return Response(content=cache[key], media_type=VOICE_MEDIA[format])
    with request_db(request.app) as conn:
        row = conn.execute("SELECT reply_user_language, detected_language FROM messages WHERE id = ? AND user_id = ?",
                           (message_id, user_id)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="No such reply for this rider.")
    text = row["reply_user_language"] or ""
    audio, warnings = speak_reply(text, voice_language(text, row["detected_language"]), fmt=format)
    if audio is None:    # too long to speak, or the voice service failed: the text reply stands, and the page says why
        return Response(status_code=204, headers={"X-Voice-Warnings": "; ".join(warnings)[:300]})
    cache[key] = audio
    while len(cache) > VOICE_CACHE_SIZE:
        cache.popitem(last=False)
    return Response(content=audio, media_type=VOICE_MEDIA[format])


@router.get("/today")
def today(request: Request, user_id: str) -> dict:
    """Today's figures for the strip at the top of the page: earned, spent, kept, and the target. Computed
    from the rider's own entries (SQL, no model); refreshed by the page after every reply."""
    from app.core import tools
    day = now_ist().date()
    with request_db(request.app) as conn:
        s = tools.get_summary(conn, user_id, day, day)
        target = tools.get_target(conn, user_id, day)
    out = {"income": s["income"], "expense": s["expense"], "kept": s["profit"], "target": target}
    if target:
        out["target_percent"] = min(100, round(100 * s["income"] / target))
    return out


@router.get("/rider")
def rider(request: Request, user_id: str) -> dict:
    """Whether a rider id exists, so the page can open a rider made on another device by pasting its id.
    Only answers for the id given: there is no list of riders, so visitors cannot browse each other's books."""
    with request_db(request.app) as conn:
        exists = conn.execute("SELECT 1 FROM users WHERE id = ?", (user_id,)).fetchone() is not None
        sample = exists and demo_data.has_sample(conn, user_id)
        signed_up = db.get_profile(conn, user_id) if exists else None
        name = (signed_up or {}).get("name") or (demo_data.profile_of(conn, user_id).name if sample else None)
    return {"exists": exists, "name": name}


@router.post("/location")
def location(request: Request, user_id: str = Form(...), lat: str = Form(...), lon: str = Form(...),
             accuracy_m: str | None = Form(None), fix_time: str | None = Form(None),
             device_time: str | None = Form(None), device_tz: str | None = Form(None)) -> dict:
    """A location ping from the app while sharing is on and the page is open, between messages. Dropped (not
    stored) when the rider has not moved since a moment ago. Never counts against the message limit."""
    try:
        loc = presence.parse(lat, lon, accuracy_m, fix_time, device_time)
    except presence.LocationError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    with request_db(request.app) as conn:
        if conn.execute("SELECT 1 FROM users WHERE id = ?", (user_id,)).fetchone() is None:
            return {"stored": False, "reason": "unknown rider"}
        row_id, place = presence.record(conn, user_id, now_ist(), "ping", loc, device_time, device_tz)
    return {"stored": row_id is not None, **presence.now_label(place, now_ist())}


@router.post("/location/forget")
def location_forget(request: Request, user_id: str = Form(...)) -> dict:
    """Delete every place this rider was seen at (the app's "Forget my places")."""
    with request_db(request.app) as conn:
        return {"removed": presence.forget(conn, user_id)}


@router.post("/demo/start")
def demo_start(request: Request, user_id: str = Form(...)) -> dict:
    """Called by the page on load: with DEMO_DATA on, a new rider's book is filled with sample entries.
    Only a new book counts, and against its own limit (DEMO_MAX_SAMPLES_PER_HOUR), never against messages:
    clicking "New rider" many times must not stop the visitor from talking to Munshi."""
    if not demo_data.enabled():
        return {"enabled": False, "sample": False, "added": 0}
    with request_db(request.app) as conn:
        new = conn.execute("SELECT 1 FROM users WHERE id = ?", (user_id,)).fetchone() is None
        if new:
            if request.app.state.sample_limiter.check(visitor_of(request)):
                raise HTTPException(status_code=429, detail=SAMPLES)
        added = demo_data.for_new_user(conn, user_id, db.ensure_user(conn, user_id), now_ist().date())
        rider = demo_data.profile_of(conn, user_id)
        return {"enabled": True, "sample": demo_data.has_sample(conn, user_id), "added": added,
                "days": rider.days, "rider": {"name": rider.name, "about": rider.about},
                # which of the sample riders this is, so the page's "New rider" can pick a different person
                "rider_index": next((i for i, p in enumerate(demo_data.PERSONAS) if p is rider), None),
                "rider_count": len(demo_data.PERSONAS)}


@router.post("/register")
def register(
    request: Request,
    user_id: str = Form(...),
    state: str | None = Form(None),
    text: str | None = Form(None),
    audio: UploadFile | None = File(None),  # noqa: B008 (FastAPI reads it)
    way: str = Form("hinglish"),
) -> dict:
    """Sign a new rider up by voice: name, city, apps, and a sample book or not (app/core/registration.py).
    With no state, returns the first question. Otherwise reads one answer (a voice note or typed text) and
    returns the next question; after the last one, creates the rider. Each answer counts as a message."""
    blocked = request.app.state.limiter.check(visitor_of(request))
    if blocked:
        raise HTTPException(status_code=429, detail=blocked)
    try:
        current = registration.load_state(state)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not current:
        return registration.start(way if way in registration.LANGUAGE else "hinglish")
    heard_text = (text or "").strip()
    if audio is not None:
        from app.audio import prepare_audio
        from app.stt import get_stt
        try:
            heard_text = get_stt().transcribe(prepare_audio(audio.file.read(), audio.filename)).text
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except ServiceUnavailableError as exc:
            raise HTTPException(status_code=502, detail=f"A speech service is unavailable: {exc}")
    if not heard_text:
        raise HTTPException(status_code=400, detail="say or type an answer")
    try:
        out = registration.answer(current, heard_text)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    out["transcript"] = heard_text
    if not out["done"]:
        return out
    if out["state"].get("sample") and request.app.state.sample_limiter.check(visitor_of(request)):
        out["state"]["sample"] = False              # too many sample books this hour: an empty one instead
    with request_db(request.app) as conn:
        try:
            made = registration.finish(conn, user_id, out["state"], now_ist().date())
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc))
    return {**out, **made, "user_id": user_id}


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
