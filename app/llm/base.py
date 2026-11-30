"""The one interface the rest of the app knows about. No vendor names, no vendor request shapes.

Token budgets are generous on purpose: a reasoning model spends part of `max_tokens` thinking, and a small
budget leaves it with nothing to say (an empty reply). `max_tokens=None` means the provider's own generous
default (configurable: BRAIN_MAX_TOKENS_CHOOSE, BRAIN_MAX_TOKENS_REPLY). Unused headroom costs nothing.

A provider does exactly two things:
  * `choose_actions`  - given tools, say which to call and with what arguments;
  * `complete`        - turn a prompt into text.

Everything that makes the model safe to use (schema validation, the number guards, confirm-before-save)
lives in app/core and works the same whichever provider answers.
"""
from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class ToolCall:
    name: str
    args: dict = field(default_factory=dict)


class LlmProvider(Protocol):
    name: str

    def choose_actions(self, system: str, tools: list[dict], user: str, max_tokens: int | None = None) -> list[ToolCall]:
        """`tools` are neutral definitions: {"name", "description", "input_schema"}. Returns the calls the
        model chose - possibly none. Raises LlmUnavailableError when the provider itself failed."""
        ...

    def complete(self, system: str, user: str, max_tokens: int | None = None) -> str:
        """Plain text out. Raises LlmUnavailableError when the provider itself failed."""
        ...
