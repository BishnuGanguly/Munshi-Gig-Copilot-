"""Voice replies: synthesise the reply and convert it to a WhatsApp voice note.

Never raises: if anything fails the caller still has the text reply and gets a warning back."""
import logging
import os

from app.audio import to_mp3, to_voice_note
from app.errors import AudioError, ServiceUnavailableError
from .base import TtsProvider

log = logging.getLogger("munshi.tts")

# Languages Bulbul speaks (Sarvam's 11). Anything else is answered in English.
TTS_LANGUAGES = {"en-IN", "hi-IN", "bn-IN", "gu-IN", "kn-IN", "ml-IN", "mr-IN", "od-IN", "pa-IN", "ta-IN", "te-IN"}


def get_tts() -> TtsProvider:
    name = os.getenv("TTS_PROVIDER", "mock")
    if name == "mock":
        from .mock import MockTts
        return MockTts()
    if name == "sarvam":
        from .sarvam import SarvamTts
        return SarvamTts()
    raise ValueError(f"Unknown TTS_PROVIDER: {name!r} (use sarvam or mock)")


def max_chars() -> int:
    # Long enough for any reply Munshi writes (KB answers and overviews run to ~700 chars, more in Indic scripts);
    # the Sarvam provider splits long text into pieces itself, so this only stops runaway text.
    return int(os.getenv("VOICE_MAX_CHARS", "2500"))


VOICE_FORMATS = {"ogg": to_voice_note, "mp3": to_mp3}      # OGG/Opus for WhatsApp-style notes; MP3 plays everywhere


def speak(text: str, language: str, tts: TtsProvider | None = None,
          fmt: str = "ogg") -> tuple[bytes | None, list[str]]:
    """Synthesise a reply that is ALREADY in the language to speak (the LLM-first path).

    No language juggling and no translation service: the brain's renderer produced the text and its code.
    Returns (ogg_opus_bytes | None, warnings) and never raises - the text reply always stands.
    """
    if not text.strip():
        return None, []
    if len(text) > max_chars():
        return None, ["voice_skipped_long_reply"]
    try:
        provider = tts or get_tts()
        return VOICE_FORMATS[fmt](provider.synthesize(text, language)), []
    except (ServiceUnavailableError, AudioError, ValueError, RuntimeError) as exc:
        log.warning("voice reply failed: %s", exc)
        return None, [f"voice_reply_failed: {exc}"]
