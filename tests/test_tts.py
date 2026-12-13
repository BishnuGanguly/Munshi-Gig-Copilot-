import base64
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.audio import to_voice_note
from app.errors import TtsUnavailableError
from app.main import create_app
from app.tts.mock import MockTts
from app.tts.sarvam import SarvamTts
from app.tts.service import speak
from tests.audio_helpers import make_audio


def b64wav(seconds=1.0):
    return base64.b64encode(make_audio("wav", seconds)).decode()


def sarvam(handler, **kw):
    return SarvamTts(api_key="k", transport=httpx.MockTransport(handler), retries=kw.pop("retries", 1), **kw)


# ---------------------------------------------------------------- conversion and mock
def test_voice_note_is_ogg_opus():
    ogg = to_voice_note(MockTts().synthesize("Saved. Today's profit is ₹1,150.", "en-IN"))
    assert ogg[:4] == b"OggS" and b"OpusHead" in ogg[:200]


# ---------------------------------------------------------------- Sarvam TTS (mocked HTTP)
def test_sarvam_tts_request_and_decoding():
    seen = {}

    def handler(request):
        seen["key"] = request.headers["api-subscription-key"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"audios": [b64wav()]})

    wav = sarvam(handler).synthesize("आज का मुनाफ़ा 1150 है", "hi-IN")
    assert wav[:4] == b"RIFF" and seen["key"] == "k"
    assert seen["body"] == {"text": "आज का मुनाफ़ा 1150 है", "target_language_code": "hi-IN", "speaker": "ritu_hi_customer",
                            "model": "bulbul:v4-flash"}


def test_sarvam_tts_retries_with_other_language_field_name():
    bodies = []

    def handler(request):
        bodies.append(json.loads(request.content))
        return (httpx.Response(422, text='{"error":{"message":"Unknown field: target_language_code"}}')
                if "target_language_code" in bodies[-1] else httpx.Response(200, json={"audios": [b64wav()]}))

    assert sarvam(handler).synthesize("hello", "en-IN")[:4] == b"RIFF"
    assert "language_code" in bodies[1] and "target_language_code" not in bodies[1]


def test_sarvam_tts_long_text_is_chunked_and_joined():
    calls = []

    def handler(request):
        calls.append(json.loads(request.content)["text"])
        return httpx.Response(200, json={"audios": [b64wav(1.0)]})

    wav = sarvam(handler).synthesize(("यह एक वाक्य है। " * 300).strip(), "hi-IN")
    assert len(calls) > 1 and all(len(c) <= 1400 for c in calls)
    import io, wave
    with wave.open(io.BytesIO(wav)) as f:
        assert f.getnframes() / f.getframerate() > 1.5   # several chunks joined, not just the first


@pytest.mark.parametrize("status,match", [(403, "API key"), (500, "failed after")])
def test_sarvam_tts_errors(status, match, monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)
    with pytest.raises(TtsUnavailableError, match=match):
        sarvam(lambda r: httpx.Response(status, text="x")).synthesize("hi", "en-IN")


def test_sarvam_tts_bad_payloads(monkeypatch):
    with pytest.raises(TtsUnavailableError, match="SARVAM_API_KEY"):
        SarvamTts(transport=httpx.MockTransport(lambda r: httpx.Response(200))).synthesize("hi", "en-IN")
    with pytest.raises(TtsUnavailableError):
        sarvam(lambda r: httpx.Response(200, json={"nope": 1})).synthesize("hi", "en-IN")
    with pytest.raises(TtsUnavailableError, match="decoded"):
        sarvam(lambda r: httpx.Response(200, json={"audios": [base64.b64encode(b"not a wav").decode()]})).synthesize("hi", "en-IN")


# ---------------------------------------------------------------- speak(): text already in its language
class Recorder:
    name = "rec"

    def __init__(self):
        self.calls = []

    def synthesize(self, text, lang):
        self.calls.append((text, lang))
        return MockTts().synthesize(text, lang)


def test_speak_passes_the_text_and_language_straight_through():
    """The renderer already produced the text and its language code: no juggling left to do here."""
    rec = Recorder()
    ogg, warnings = speak("आज का मुनाफ़ा ₹1150", "hi-IN", tts=rec)
    assert ogg[:4] == b"OggS" and rec.calls == [("आज का मुनाफ़ा ₹1150", "hi-IN")] and warnings == []


def test_long_reply_stays_text_only():
    ogg, warnings = speak("x" * 3000, "en-IN", tts=Recorder())
    assert ogg is None and warnings == ["voice_skipped_long_reply"]


def test_a_long_knowledge_answer_is_still_spoken():
    """A ~700-char Bengali e-Shram answer was left silent on finale day; replies that long must get a voice."""
    text = "ই-শ্রম কার্ডের জন্য আধার, ব্যাঙ্ক অ্যাকাউন্ট আর মোবাইল নম্বর লাগে। " * 14
    assert 700 < len(text) < 2500
    ogg, warnings = speak(text, "bn-IN", tts=Recorder())
    assert ogg[:4] == b"OggS" and warnings == []


def test_empty_reply_is_not_spoken():
    assert speak("   ", "en-IN", tts=Recorder()) == (None, [])


def test_tts_failure_never_raises():
    class Boom:
        name = "boom"

        def synthesize(self, text, lang):
            raise TtsUnavailableError("down")

    ogg, warnings = speak("Saved.", "en-IN", tts=Boom())
    assert ogg is None and warnings[0].startswith("voice_reply_failed")


# ---------------------------------------------------------------- pipeline and API
def client():
    return TestClient(create_app(":memory:"))


def test_voice_note_in_gets_voice_note_out():
    r = client().post("/process", data={"user_id": "v1"}, files={"audio": ("n.ogg", make_audio("ogg"), "audio/ogg")}).json()
    assert base64.b64decode(r["reply_audio_base64"])[:4] == b"OggS" and r["reply_audio_mime"].startswith("audio/ogg")


def test_typed_text_gets_text_only_by_default():
    r = client().post("/process", data={"user_id": "v2", "text": "Got 1400 from Swiggy"}).json()
    assert r["reply_audio_base64"] is None and r["reply_audio_mime"] is None


def _voice_note():
    return {"audio": ("n.ogg", make_audio("ogg"), "audio/ogg")}


def test_voice_mode_always_voices_typed_text():
    r = client().post("/process", data={"user_id": "v3", "text": "hello", "voice": "always"}).json()
    assert r["reply_audio_base64"] is not None


def test_voice_mode_never_silences_a_voice_note():
    r = client().post("/process", data={"user_id": "v3", "voice": "never"}, files=_voice_note()).json()
    assert r["reply_audio_base64"] is None


def test_bad_voice_mode_is_400():
    assert client().post("/process", data={"user_id": "v4", "text": "hi", "voice": "loud"}).status_code == 400


def test_speak_endpoint():
    r = client().post("/speak", data={"text": "Saved.", "language": "hi-IN"})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/ogg" and r.content[:4] == b"OggS"
    assert client().post("/speak", data={"text": "x", "language": "xx-YY"}).status_code == 400


def test_voice_failure_keeps_the_text_reply(monkeypatch):
    class Boom:
        name = "boom"

        def synthesize(self, text, lang):
            raise TtsUnavailableError("down")

    monkeypatch.setattr("app.tts.service.get_tts", lambda: Boom())
    r = client().post("/process", data={"user_id": "v5"}, files={"audio": ("n.ogg", make_audio("ogg"), "audio/ogg")}).json()
    assert r["reply_audio_base64"] is None and r["reply_english"]
    assert any(w.startswith("voice_reply_failed") for w in r["warnings"])



# ---------------------------------------------------------------- Sarvam's refusals are corrected, once each
RETIRED = ('{"error":{"message":"Model \'bulbul:v2\' has been deprecated. Please use \'bulbul:v3\' instead.",'
           '"code":"invalid_request_error","request_id":"20261130_02a881d2"}}')


def test_a_retired_model_is_replaced_by_the_one_sarvam_names():
    """The live failure on the Space (30 Nov 2026), word for word."""
    bodies = []

    def handler(request):
        bodies.append(json.loads(request.content))
        if bodies[-1]["model"] == "bulbul:v2":
            return httpx.Response(400, text=RETIRED)
        return httpx.Response(200, json={"audios": [b64wav()]})
    tts = SarvamTts(api_key="k", model="bulbul:v2", speaker="priya", retries=0, transport=httpx.MockTransport(handler))
    assert tts.synthesize("hello", "en-IN")[:4] == b"RIFF"
    assert [b["model"] for b in bodies] == ["bulbul:v2", "bulbul:v3"] and tts.model == "bulbul:v3"
    tts.synthesize("again", "en-IN")
    assert bodies[-1]["model"] == "bulbul:v3" and len(bodies) == 3        # remembered: no failed call the next time


def test_a_refused_speaker_is_left_out_so_sarvam_uses_its_default_voice():
    bodies = []

    def handler(request):
        bodies.append(json.loads(request.content))
        if "speaker" in bodies[-1]:
            return httpx.Response(422, text='{"error":{"message":"Invalid speaker anushka for model bulbul:v3"}}')
        return httpx.Response(200, json={"audios": [b64wav()]})
    tts = SarvamTts(api_key="k", model="bulbul:v3", speaker="anushka", retries=0, transport=httpx.MockTransport(handler))
    assert tts.synthesize("hello", "hi-IN")[:4] == b"RIFF"
    assert "speaker" not in bodies[1] and tts.no_speaker == {"hi-IN"}


def test_a_speaker_refused_for_one_language_is_kept_for_the_others():
    """v4 Flash voices belong to a language: a Hindi voice refused for Tamil must not cost Hindi its voice."""
    bodies = []

    def handler(request):
        b = json.loads(request.content)
        bodies.append(b)
        if b.get("speaker") and b["target_language_code"] == "ta-IN":
            return httpx.Response(400, text='{"error":{"message":"speaker ritu_hi_customer does not support ta-IN"}}')
        return httpx.Response(200, json={"audios": [b64wav()]})
    tts = SarvamTts(api_key="k", retries=0, transport=httpx.MockTransport(handler))
    tts.synthesize("vanakkam", "ta-IN")
    tts.synthesize("namaste", "hi-IN")
    tts.synthesize("vanakkam", "ta-IN")
    assert [(b["target_language_code"], b.get("speaker")) for b in bodies] == [
        ("ta-IN", "ritu_hi_customer"), ("ta-IN", None), ("hi-IN", "ritu_hi_customer"), ("ta-IN", None)]


def test_a_refused_model_falls_back_to_v3_and_its_voice():
    """If the account cannot use v4 Flash, replies are still spoken, with bulbul:v3 and a v3 voice."""
    bodies = []

    def handler(request):
        b = json.loads(request.content)
        bodies.append(b)
        if b["model"] == "bulbul:v4-flash":
            return httpx.Response(400, text='{"error":{"message":"Invalid model: bulbul:v4-flash"}}')
        return httpx.Response(200, json={"audios": [b64wav()]})
    tts = SarvamTts(api_key="k", retries=0, transport=httpx.MockTransport(handler))
    assert tts.synthesize("namaste", "hi-IN")[:4] == b"RIFF"
    tts.synthesize("namaste", "hi-IN")
    assert [(b["model"], b.get("speaker")) for b in bodies] == [
        ("bulbul:v4-flash", "ritu_hi_customer"), ("bulbul:v3", "priya"), ("bulbul:v3", "priya")]


def test_the_voice_model_and_speaker_can_be_configured(monkeypatch):
    monkeypatch.setenv("SARVAM_TTS_MODEL", "bulbul:v3")
    monkeypatch.setenv("SARVAM_TTS_SPEAKER", "priya")
    tts = SarvamTts(api_key="k")
    assert (tts.model, tts.speaker) == ("bulbul:v3", "priya")


def test_old_settings_recover_in_one_reply():
    """A .env still saying bulbul:v2 / anushka: the model is replaced, then the v2 speaker is dropped."""
    bodies = []

    def handler(request):
        b = json.loads(request.content)
        bodies.append(b)
        if b["model"] == "bulbul:v2":
            return httpx.Response(400, text=RETIRED)
        if b.get("speaker") == "anushka":
            return httpx.Response(422, text='{"error":{"message":"speaker anushka is not available for bulbul:v3"}}')
        return httpx.Response(200, json={"audios": [b64wav()]})
    tts = SarvamTts(api_key="k", model="bulbul:v2", speaker="anushka", retries=0, transport=httpx.MockTransport(handler))
    assert tts.synthesize("hello", "hi-IN")[:4] == b"RIFF"
    assert [(b["model"], b.get("speaker")) for b in bodies] == [("bulbul:v2", "anushka"), ("bulbul:v3", "anushka"),
                                                               ("bulbul:v3", None)]


def test_an_unexplained_refusal_is_reported_not_guessed_at():
    """Regression: any 400 used to be taken for a language-field problem, which wasted the second attempt."""
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(400, text='{"error":{"message":"text is too long"}}')
    tts = SarvamTts(api_key="k", retries=2, transport=httpx.MockTransport(handler))
    with pytest.raises(TtsUnavailableError, match="text is too long"):
        tts.synthesize("hello", "en-IN")
    assert len(calls) == 1
