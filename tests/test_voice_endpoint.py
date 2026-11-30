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
    monkeypatch.setattr(routes, "speak_reply", lambda text, lang: calls.append((text, lang)) or real(text, lang))
    r = say(c)
    for _ in range(3):
        assert c.post("/voice", data={"user_id": "a", "message_id": r["message_id"]}).status_code == 200
    assert len(calls) == 1


def test_it_speaks_the_reply_in_the_voice_for_its_language(c, monkeypatch):
    """Hinglish is written in Roman letters but spoken by the Hindi voice, as in the one-request path."""
    import app.api.routes as routes
    seen = []
    monkeypatch.setattr(routes, "speak_reply", lambda text, lang: seen.append((text, lang)) or (b"OggS", []))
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
