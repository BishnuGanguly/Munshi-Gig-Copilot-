"""Sarvam AI text-to-speech (Bulbul), REST.

POST https://api.sarvam.ai/text-to-speech with JSON `text`, a language code, `speaker` and `model`, and the
key in an `api-subscription-key` header; the response holds `audios`, a list of base64-encoded WAV strings.

Default model `bulbul:v4-flash` with speaker `ritu_hi_customer`. Speaker names differ between versions: v4 Flash
names look like `<persona>_<language>_<style>` and it refuses v3 names such as `priya`. When Sarvam refuses a
request it says why, and the app makes the matching correction once rather than failing:
  * a retired model with a named replacement -> that model is used from then on;
  * a speaker it does not accept -> the speaker is left out for that language only, so Sarvam uses the model's
    own default voice there and the chosen voice stays for the others;
  * a model it does not accept (e.g. not on the account's plan) -> the fallback model and its voice,
    `bulbul:v3` / `priya` (SARVAM_TTS_FALLBACK_MODEL, SARVAM_TTS_FALLBACK_SPEAKER), from then on;
  * a language field it does not know -> the other name (`target_language_code` / `language_code`; Sarvam's
    docs show both).
"""
import base64
import binascii
import logging
import os
import re
import time

import httpx

from app.audio import concat_wavs
from app.errors import AudioError, TtsUnavailableError
from app.text.chunk import split_text

log = logging.getLogger("munshi.tts.sarvam")
URL = "https://api.sarvam.ai/text-to-speech"
MAX_CHARS = 1400  # under the per-request limit of every Bulbul version seen so far


class SarvamTts:
    name = "sarvam"

    def __init__(self, api_key: str | None = None, model: str | None = None, speaker: str | None = None,
                 retries: int = 2, timeout: float = 30.0, transport: httpx.BaseTransport | None = None) -> None:
        self.api_key = api_key or os.getenv("SARVAM_API_KEY", "")
        self.model = model or os.getenv("SARVAM_TTS_MODEL", "bulbul:v4-flash")
        self.speaker = speaker or os.getenv("SARVAM_TTS_SPEAKER", "ritu_hi_customer") or None
        self.fallback_model = os.getenv("SARVAM_TTS_FALLBACK_MODEL", "bulbul:v3")
        self.fallback_speaker = os.getenv("SARVAM_TTS_FALLBACK_SPEAKER", "priya") or None
        self.no_speaker: set[str] = set()          # languages for which Sarvam refused the speaker
        self.lang_key = "target_language_code"
        self.retries = retries
        self.client = httpx.Client(timeout=timeout, transport=transport)

    def _correct(self, problem: str, tried: set, lang: str = "") -> bool:
        """Make the one change Sarvam's refusal asks for. Returns False when there is nothing left to try."""
        low = problem.lower()
        replacement = re.search(r"use '([^']+)' instead", problem)
        if "deprecat" in low and replacement and "model" not in tried:
            tried.add("model")
            log.warning("sarvam tts: %s is retired; using %s", self.model, replacement.group(1))
            self.model = replacement.group(1)
            return True
        if "speaker" in low and self.speaker and lang not in self.no_speaker and "speaker" not in tried:
            tried.add("speaker")
            log.warning("sarvam tts refused speaker %r for %s (%s); using the model's default voice there",
                        self.speaker, lang, problem[:160])
            self.no_speaker.add(lang)
            return True
        if "model" in low and self.model != self.fallback_model and "model" not in tried:
            tried.add("model")
            log.warning("sarvam tts refused model %s (%s); using %s", self.model, problem[:160], self.fallback_model)
            self.model, self.speaker = self.fallback_model, self.fallback_speaker
            self.no_speaker.clear()
            return True
        if "language" in low and "lang" not in tried:
            tried.add("lang")
            other = "language_code" if self.lang_key == "target_language_code" else "target_language_code"
            log.warning("sarvam tts refused %s (%s); trying %s", self.lang_key, problem[:160], other)
            self.lang_key = other
            return True
        return False

    def _call(self, text: str, lang: str) -> list[str]:
        if not self.api_key:
            raise TtsUnavailableError("SARVAM_API_KEY is not set.")
        tried: set = set()
        last: Exception | None = None
        attempt = 0
        while attempt <= self.retries:
            body = {"text": text, self.lang_key: lang, "model": self.model}
            if self.speaker and lang not in self.no_speaker:
                body["speaker"] = self.speaker
            try:
                resp = self.client.post(URL, headers={"api-subscription-key": self.api_key}, json=body)
            except httpx.HTTPError as exc:
                last = exc
            else:
                if resp.status_code == 200:
                    try:
                        audios = resp.json()["audios"]
                        if not audios:
                            raise KeyError("audios")
                        return audios
                    except (ValueError, KeyError, TypeError):
                        raise TtsUnavailableError(f"Unexpected Sarvam TTS response: {resp.text[:200]!r}")
                if resp.status_code in (401, 403):
                    raise TtsUnavailableError(f"Sarvam rejected the API key (HTTP {resp.status_code}).")
                if resp.status_code in (400, 422):
                    if self._correct(resp.text, tried, lang):        # a correction is not a retry: try it straight away
                        continue
                    raise TtsUnavailableError(f"Sarvam rejected the request: {resp.text[:300]}")
                last = TtsUnavailableError(f"Sarvam HTTP {resp.status_code}: {resp.text[:200]}")
            if attempt < self.retries:
                time.sleep(0.5 * 2 ** attempt)
            attempt += 1
        raise TtsUnavailableError(f"Sarvam TTS failed after {self.retries + 1} attempts: {last}")

    def synthesize(self, text: str, lang: str) -> bytes:
        wavs: list[bytes] = []
        for piece in split_text(text, MAX_CHARS):
            for item in self._call(piece, lang):
                try:
                    wavs.append(base64.b64decode(item, validate=False))
                except (binascii.Error, ValueError) as exc:
                    raise TtsUnavailableError("Sarvam returned audio that is not valid base64.") from exc
        try:
            return concat_wavs(wavs)
        except AudioError as exc:
            raise TtsUnavailableError("Sarvam returned audio that could not be decoded.") from exc
