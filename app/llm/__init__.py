"""The model provider, chosen by configuration.

    BRAIN=sarvam                 Sarvam's chat model (sarvam-105b), billed in rupees, using SARVAM_API_KEY
    BRAIN=openai                 any OpenAI-compatible chat API (DeepSeek, OpenRouter, a self-hosted server...):
                                 BRAIN_BASE_URL (e.g. https://api.deepseek.com/v1), BRAIN_MODEL (required) and
                                 BRAIN_API_KEY (sent as Authorization: Bearer). For comparing models.
    BRAIN=none                   off: the assistant says the model key is not set

Overrides: BRAIN_MODEL (or BRAIN_MODEL_SARVAM), BRAIN_BASE_URL_SARVAM, BRAIN_REASONING_SARVAM, and the budgets:
BRAIN_MAX_TOKENS_CHOOSE (default 16384), BRAIN_MAX_TOKENS_REPLY (default 8192), BRAIN_TIMEOUT (seconds, default 60). Another provider
would be one new class implementing app/llm/base.py.
"""
import os

from .base import LlmProvider, ToolCall
from .openai_compat import OpenAICompatProvider

# Confirmed live: POST /v1/chat/completions, the key in an `api-subscription-key` header, model `sarvam-105b`.
SARVAM_URL = "https://api.sarvam.ai/v1"
SARVAM_MODEL = "sarvam-105b"
# sarvam-105b reasons by default and its reasoning tokens count against max_tokens. Choosing an action gets a
# little thinking; rewording a sentence gets none (null turns thinking off, per Sarvam's docs).
SARVAM_REASONING = {"choose": "low", "complete": "off"}
KNOWN = ["sarvam", "openai"]


def build_provider(name: str = "sarvam") -> LlmProvider:
    """The provider by name. Cheap: nothing is contacted and no key is needed until it is used."""
    name = name.strip().lower()
    if name == "openai":
        return _openai_compatible()
    if name != "sarvam":
        raise ValueError(f"Unknown BRAIN provider {name!r}. Choose from: none, {', '.join(KNOWN)}")
    override = os.getenv("BRAIN_REASONING_SARVAM")          # low | medium | high | off | omit, both calls
    reasoning = {"choose": override, "complete": override} if override else dict(SARVAM_REASONING)
    model = os.getenv("BRAIN_MODEL_SARVAM") or os.getenv("BRAIN_MODEL") or SARVAM_MODEL
    return OpenAICompatProvider("sarvam", os.getenv("BRAIN_BASE_URL_SARVAM") or SARVAM_URL, model,
                                os.getenv("SARVAM_API_KEY"), "header:api-subscription-key", reasoning=reasoning,
                                timeout=_number("BRAIN_TIMEOUT", 60.0, float),
                                max_tokens_choose=_number("BRAIN_MAX_TOKENS_CHOOSE", 16384, int),
                                max_tokens_reply=_number("BRAIN_MAX_TOKENS_REPLY", 8192, int))


def _openai_compatible() -> LlmProvider:
    """Another model behind an OpenAI-compatible API. Reasoning effort is sent only if BRAIN_REASONING is set:
    not every server accepts the field."""
    base, model = os.getenv("BRAIN_BASE_URL", "").strip(), os.getenv("BRAIN_MODEL", "").strip()
    if not base.startswith("https://") or not model:
        raise ValueError("BRAIN=openai needs BRAIN_BASE_URL (https://...) and BRAIN_MODEL")
    effort = os.getenv("BRAIN_REASONING")
    reasoning = {"choose": effort, "complete": effort} if effort else {}
    return OpenAICompatProvider("openai", base, model, os.getenv("BRAIN_API_KEY"), "bearer", reasoning=reasoning,
                                timeout=_number("BRAIN_TIMEOUT", 60.0, float),
                                max_tokens_choose=_number("BRAIN_MAX_TOKENS_CHOOSE", 16384, int),
                                max_tokens_reply=_number("BRAIN_MAX_TOKENS_REPLY", 8192, int))


def _number(name: str, default, kind):
    """A positive number from the environment, or the default if unset or not a positive number."""
    try:
        value = kind(os.getenv(name, "") or default)
    except ValueError:
        return default
    return value if value > 0 else default


def _config_key() -> tuple:
    names = ("BRAIN", "BRAIN_MODEL", "BRAIN_MODEL_SARVAM", "BRAIN_BASE_URL_SARVAM", "BRAIN_REASONING_SARVAM",
             "SARVAM_API_KEY", "BRAIN_BASE_URL", "BRAIN_API_KEY", "BRAIN_REASONING", "BRAIN_MAX_TOKENS_CHOOSE", "BRAIN_MAX_TOKENS_REPLY", "BRAIN_TIMEOUT")
    return tuple(os.getenv(n) for n in names)


_cache: dict[tuple, LlmProvider | None] = {}


def get_provider() -> LlmProvider | None:
    """The configured provider, or None when BRAIN=none. Cached while the configuration is unchanged, so
    connections are reused across messages."""
    key = _config_key()
    if key not in _cache:
        name = os.getenv("BRAIN", "none").strip().lower()
        _cache[key] = None if name in ("", "none") else build_provider(name)
    return _cache[key]


__all__ = ["get_provider", "build_provider", "LlmProvider", "ToolCall", "KNOWN"]
