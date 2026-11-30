"""POST /voice: the voice note for a reply already given, fetched after the text so the rider reads first."""
import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def c():
    return TestClient(create_app(":memory:"))


def say(c, user="a", text="haan", voice="never"):
    return c.post("/process", data={"user_id": user, "text": text, "voice": voice}).json()


def test_the_text_comes_back_without_a_voice_and_with_a_message_id(c):
    r = say(c)
    assert r["reply_audio_base64"] is None and isinstance(r["message_id"], int)


def test_the_voice_of_a_reply(c):
    r = say(c)
    v = c.post("/voice", data={"user_id": "a", "message_id": r["message_id"]})
    assert v.status_code == 200 and v.headers["content-type"] == "audio/ogg" and v.content[:4] == b"OggS"


def test_only_the_riders_own_reply(c):
    r = say(c, user="a")
    assert c.post("/voice", data={"user_id": "b", "message_id": r["message_id"]}).status_code == 404
    assert c.post("/voice", data={"user_id": "a", "message_id": 99999}).status_code == 404


def test_a_replay_costs_nothing(c, monkeypatch):
    calls = []
    import app.api.routes as routes
    real = routes.speak_reply
    monkeypatch.setattr(routes, "speak_reply", lambda text, lang, fmt="ogg": calls.append((text, lang)) or real(text, lang, fmt=fmt))
    r = say(c)
    for _ in range(3):
        assert c.post("/voice", data={"user_id": "a", "message_id": r["message_id"]}).status_code == 200
    assert len(calls) == 1


def test_it_speaks_the_reply_in_the_voice_for_its_language(c, monkeypatch):
    """Hinglish is written in Roman letters but spoken by the Hindi voice, as in the one-request path."""
    import app.api.routes as routes
    seen = []
    monkeypatch.setattr(routes, "speak_reply", lambda text, lang, fmt="ogg": seen.append((text, lang)) or (b"OggS", []))
    r = say(c)
    c.app.state.db.execute("UPDATE messages SET reply_user_language = 'Kuch pending nahi hai.', "
                           "detected_language = 'hi-Latn' WHERE id = ?", (r["message_id"],))
    c.post("/voice", data={"user_id": "a", "message_id": r["message_id"]})
    assert seen == [("Kuch pending nahi hai.", "hi-IN")]


def test_a_reply_too_long_to_speak_returns_no_voice(c, monkeypatch):
    monkeypatch.setenv("VOICE_MAX_CHARS", "5")
    r = say(c)
    v = c.post("/voice", data={"user_id": "a", "message_id": r["message_id"]})
    assert v.status_code == 204 and "voice_skipped_long_reply" in v.headers["x-voice-warnings"]


def test_the_voice_is_not_counted_against_the_demo_limits(monkeypatch):
    monkeypatch.setenv("DEMO_MAX_PER_HOUR", "1")
    c = TestClient(create_app(":memory:"))
    r = say(c)
    for _ in range(3):
        assert c.post("/voice", data={"user_id": "a", "message_id": r["message_id"]}).status_code == 200
    assert c.post("/process", data={"user_id": "a", "text": "haan"}).status_code == 429   # the message was


def test_the_one_request_path_still_works_for_api_users(c):
    r = c.post("/process", data={"user_id": "a", "text": "haan", "voice": "always"}).json()
    assert r["reply_audio_base64"] and r["message_id"]


def test_mp3_for_browsers_that_cannot_play_ogg(c):
    """iPhone Safari may not play OGG/Opus, so the page asks for MP3 there."""
    r = say(c)
    v = c.post("/voice", data={"user_id": "a", "message_id": r["message_id"], "format": "mp3"})
    assert v.status_code == 200 and v.headers["content-type"] == "audio/mpeg"
    assert v.content[:3] == b"ID3" or v.content[0] == 0xFF          # an MP3 header or frame sync


def test_an_unknown_format_is_refused(c):
    r = say(c)
    assert c.post("/voice", data={"user_id": "a", "message_id": r["message_id"], "format": "flac"}).status_code == 400


def test_each_format_is_cached_separately(c, monkeypatch):
    import app.api.routes as routes
    real, calls = routes.speak_reply, []
    monkeypatch.setattr(routes, "speak_reply", lambda text, lang, fmt="ogg": calls.append(fmt) or real(text, lang, fmt=fmt))
    r = say(c)
    for fmt in ("ogg", "mp3", "ogg", "mp3"):
        c.post("/voice", data={"user_id": "a", "message_id": r["message_id"], "format": fmt})
    assert calls == ["ogg", "mp3"]


def test_the_page_picks_a_playable_format_and_says_why_there_is_no_voice():
    from pathlib import Path
    page = (Path(__file__).resolve().parent.parent / "app" / "web" / "index.html").read_text(encoding="utf-8")
    assert 'canPlayType(\'audio/ogg; codecs="opus"\') ? "ogg" : "mp3"' in page
    assert 'f.append("format", VOICE_FORMAT);' in page
    assert '"No voice for this reply: " + why' in page and 'res.headers.get("X-Voice-Warnings")' in page


def test_replies_are_spoken_by_default_even_for_typed_messages():
    from pathlib import Path
    page = (Path(__file__).resolve().parent.parent / "app" / "web" / "index.html").read_text(encoding="utf-8")
    assert '<option value="always" selected>always</option>' in page


# ------------------------------------------------------------------ the voice is chosen from the reply's own text
@pytest.mark.parametrize("text, rider, voice", [
    ("Save ho gaya. Kharche ke baad ₹1,150 bache.", "en-IN", "hi-IN"),   # STT called Hinglish English: Hindi voice
    ("Save ho gaya.", "hi-IN", "hi-IN"),                                  # short Hinglish from a Hindi speaker
    ("सेव हो गया। खर्च के बाद ₹1,150 बचे।", "en-IN", "hi-IN"),
    ("சேமிக்கப்பட்டது. ₹1,150 மீதம்.", "hi-IN", "ta-IN"),
    ("ಉಳಿಸಲಾಗಿದೆ. ₹1,150 ಉಳಿದಿದೆ.", None, "kn-IN"),
    ("Saved. Today ₹1,400 in, ₹250 spent: ₹1,150 after costs.", "en-IN", "en-IN"),
    ("Saved. Today's profit is ₹500.", "ta-IN", "en-IN"),                # English text is not read by the Tamil voice
])
def test_the_voice_matches_the_language_the_reply_is_written_in(text, rider, voice):
    from app.core.brain import voice_language
    assert voice_language(text, rider) == voice


def test_the_voice_endpoint_uses_the_replys_language_not_only_the_riders(c, monkeypatch):
    """Regression: the voice followed speech-to-text's label for the rider's audio, so a Hinglish reply to speech
    labelled English was read by the English voice."""
    import app.api.routes as routes
    seen = []
    monkeypatch.setattr(routes, "speak_reply", lambda text, lang, fmt="ogg": seen.append(lang) or (b"OggS", []))
    r = say(c)
    c.app.state.db.execute("UPDATE messages SET reply_user_language = 'Save ho gaya. Kharche ke baad ₹1,150 bache.', "
                           "detected_language = 'en-IN' WHERE id = ?", (r["message_id"],))
    c.post("/voice", data={"user_id": "a", "message_id": r["message_id"]})
    assert seen == ["hi-IN"]


def test_every_language_the_voice_is_given_is_one_sarvam_speaks():
    from app.core.brain import SPEAKABLE, voice_language
    from app.tts.service import TTS_LANGUAGES
    assert SPEAKABLE == TTS_LANGUAGES                         # bulbul:v3's eleven languages
    for text in ("x", "हाँ", "சரி", "ಹೌದು", "হ্যাঁ", "అవును", "ਹਾਂ", "હા", "ହଁ", "അതെ", "Haan theek hai, save ho gaya"):
        assert voice_language(text, None) in TTS_LANGUAGES
