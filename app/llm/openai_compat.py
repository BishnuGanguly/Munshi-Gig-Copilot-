"""Any provider that speaks the OpenAI-style Chat Completions protocol.

Sarvam speaks it, and so do many others (OpenAI, Groq, Ollama, vLLM ...), so one adapter with a base URL, an
auth style and a model covers them. Only Sarvam is the planned target.

Wire shape handled here:
  request   {"model", "messages": [system, user], "max_tokens", "tools": [{"type":"function","function":{...}}],
             "tool_choice": "auto"}
  response  choices[0].message.tool_calls[].function.{name, arguments}   <- `arguments` is a JSON STRING
            choices[0].message.content                                   <- text, possibly with <think> blocks
"""
import json
import logging
import re
import time

import httpx

from app.errors import LlmUnavailableError
from .base import ToolCall

log = logging.getLogger("munshi.llm.openai_compat")
MIN_MAX_TOKENS = 1024          # never halve the budget below this when a provider refuses a larger one
_THINK = re.compile(r"<think>.*?</think>", re.S | re.I)


def simplify_schema(schema):
    """Make one of our schemas safe for providers with a stricter or narrower JSON-Schema dialect.

    Our own schemas say a field may be `null` (`"type": ["string","null"]`, an enum containing None). Several
    providers reject unions and null enum members. Every such field is optional anyway, so dropping `null` from
    the advertised schema loses nothing; our registry still validates against the ORIGINAL schema, which keeps
    accepting a stray null.
    """
    if isinstance(schema, list):
        return [simplify_schema(s) for s in schema]
    if not isinstance(schema, dict):
        return schema
    out = {}
    for key, value in schema.items():
        if key == "type" and isinstance(value, list):
            non_null = [t for t in value if t != "null"]
            out[key] = non_null[0] if len(non_null) == 1 else non_null
        elif key == "enum" and isinstance(value, list):
            out[key] = [v for v in value if v is not None]
        else:
            out[key] = simplify_schema(value)
    return out


def to_openai_tools(tools: list[dict]) -> list[dict]:
    return [{"type": "function",
             "function": {"name": t["name"], "description": t["description"],
                          "parameters": simplify_schema(t["input_schema"])}} for t in tools]


def strip_reasoning(text: str) -> str:
    """Some models put their reasoning in the reply inside <think> tags. Drop it; if the reply was cut off in
    the middle of thinking, there is no answer, so return nothing."""
    text = _THINK.sub("", text)
    if re.search(r"<think>", text, re.I):
        return ""
    return text.strip()


def _text_of(content) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):          # some servers return [{"type": "text", "text": "..."}]
        return "".join(p.get("text", "") for p in content if isinstance(p, dict))
    return ""


class OpenAICompatProvider:
    """`auth` is "bearer" (Authorization: Bearer <key>), "header:<Name>" (the key in a custom header, as
    Sarvam's `api-subscription-key` does), or "none" (a local server)."""

    def __init__(self, name: str, base_url: str, model: str, api_key: str | None = None, auth: str = "bearer",
                 retries: int = 2, timeout: float = 60.0, transport: httpx.BaseTransport | None = None,
                 reasoning: dict | None = None, max_tokens_choose: int = 16384,
                 max_tokens_reply: int = 8192) -> None:
        """`reasoning` sets `reasoning_effort` per kind of call, e.g. {"choose": "low", "complete": "off"}.
        A value is low / medium / high, "off" (sent as null, which turns thinking off) or "omit" (not sent).
        Omitted by default, so providers without the field are unaffected."""
        self.name = name
        # Generous on purpose: a reasoning model spends part of max_tokens thinking, and running out leaves an
        # empty reply. Unused budget costs nothing (only tokens produced are billed).
        self.max_tokens_choose, self.max_tokens_reply = max_tokens_choose, max_tokens_reply
        self._max_tokens_cap: int | None = None     # learnt if the provider refuses a budget as too large
        self.reasoning = dict(reasoning or {})
        self._reasoning_rejected = False
        self.last_finish: str | None = None
        self.last_usage: dict = {}
        self.last_response: dict = {}          # the provider's whole reply, kept so a failure can be read, not guessed
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.model, self.api_key, self.auth, self.retries = model, api_key or "", auth, retries
        self.client = httpx.Client(timeout=timeout, transport=transport)

    def _headers(self) -> dict:
        if self.auth == "none":
            return {}
        if not self.api_key:
            raise LlmUnavailableError(f"{self.name}: no API key is set.")
        if self.auth == "bearer":
            return {"Authorization": f"Bearer {self.api_key}"}
        if self.auth.startswith("header:"):
            return {self.auth.split(":", 1)[1]: self.api_key}
        raise LlmUnavailableError(f"{self.name}: unknown auth style {self.auth!r}")

    def _reasoning_field(self, kind: str) -> dict:
        value = self.reasoning.get(kind, "omit")
        if self._reasoning_rejected or value in (None, "omit", ""):
            return {}
        return {"reasoning_effort": None if value == "off" else value}

    def _post(self, body: dict) -> dict:
        headers = self._headers()
        last: Exception | None = None
        for attempt in range(self.retries + 1):
            try:
                resp = self.client.post(self.url, headers=headers, json=body)
            except httpx.HTTPError as exc:
                last = exc
            else:
                if resp.status_code == 200:
                    try:
                        return resp.json()
                    except ValueError:
                        raise LlmUnavailableError(f"{self.name}: non-JSON response: {resp.text[:200]!r}")
                if resp.status_code in (401, 403):
                    raise LlmUnavailableError(f"{self.name} rejected the API key (HTTP {resp.status_code}).")
                if (resp.status_code in (400, 422) and body.get("max_tokens", 0) > MIN_MAX_TOKENS
                        and "token" in resp.text.lower()):
                    # The budget is above what this model allows. Halve it, remember the cap, and try again.
                    smaller = max(MIN_MAX_TOKENS, body["max_tokens"] // 2)
                    log.warning("%s refused max_tokens=%d (%s); trying %d", self.name, body["max_tokens"],
                                resp.text[:120], smaller)
                    self._max_tokens_cap = smaller
                    return self._post({**body, "max_tokens": smaller})
                if resp.status_code in (400, 422) and "reasoning_effort" in body:
                    # A provider that does not know the field. Drop it for good and try once more.
                    log.warning("%s rejected reasoning_effort (%s); not sending it again", self.name, resp.text[:160])
                    self._reasoning_rejected = True
                    return self._post({k: v for k, v in body.items() if k != "reasoning_effort"})
                if resp.status_code in (400, 404, 422):
                    raise LlmUnavailableError(f"{self.name} rejected the request (HTTP {resp.status_code}): "
                                              f"{resp.text[:300]}")
                last = LlmUnavailableError(f"{self.name} HTTP {resp.status_code}: {resp.text[:200]}")
            if attempt < self.retries:
                time.sleep(0.5 * 2 ** attempt)
        raise LlmUnavailableError(f"{self.name} failed after {self.retries + 1} attempts: {last}")

    def _message(self, data: dict) -> dict:
        try:
            choice = data["choices"][0]
            message = choice["message"] or {}
        except (KeyError, IndexError, TypeError):
            raise LlmUnavailableError(f"unexpected response shape: {str(data)[:200]}")
        self.last_response = data
        self.last_finish = choice.get("finish_reason")
        usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        self.last_usage = usage
        log.info("%s finish=%s usage=%s", self.name, self.last_finish, usage)
        return message

    def _ran_dry(self) -> LlmUnavailableError:
        return LlmUnavailableError(
            f"{self.name} stopped at the token limit before it answered (finish_reason=length, usage={self.last_usage}). "
            f"It is probably a reasoning model that spent the budget thinking: lower its reasoning effort "
            f"(BRAIN_REASONING_{self.name.upper()}) or raise max_tokens.")

    def _budget(self, asked: int | None, default: int) -> int:
        budget = asked or default
        return min(budget, self._max_tokens_cap) if self._max_tokens_cap else budget

    def choose_actions(self, system: str, tools: list[dict], user: str, max_tokens: int | None = None) -> list[ToolCall]:
        data = self._post({"model": self.model, "max_tokens": self._budget(max_tokens, self.max_tokens_choose), "tools": to_openai_tools(tools),
                           "tool_choice": "auto", **self._reasoning_field("choose"),
                           "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})
        message = self._message(data)
        calls: list[ToolCall] = []
        for tc in message.get("tool_calls") or []:
            fn = (tc or {}).get("function") or {}
            name, raw = fn.get("name"), fn.get("arguments")
            if not name:
                continue
            if raw in (None, ""):
                args = {}                                    # a tool with no arguments
            elif isinstance(raw, dict):
                args = raw                                   # some servers decode it for us
            else:
                try:
                    args = json.loads(raw)
                except (ValueError, TypeError):
                    log.warning("%s sent malformed arguments for %s: %r", self.name, name, str(raw)[:120])
                    continue                                 # an unusable call is no call
            calls.append(ToolCall(name, args))
        log.info("%s model=%s calls=%s", self.name, self.model, [c.name for c in calls])
        if not calls and self.last_finish == "length":
            raise self._ran_dry()                      # truncated, not "chose nothing": a fallback may do better
        return calls

    def complete(self, system: str, user: str, max_tokens: int | None = None) -> str:
        data = self._post({"model": self.model, "max_tokens": self._budget(max_tokens, self.max_tokens_reply), **self._reasoning_field("complete"),
                           "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})
        text = strip_reasoning(_text_of(self._message(data).get("content")))
        if not text and self.last_finish == "length":
            raise self._ran_dry()
        return text
