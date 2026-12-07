"""Meaning vectors for passages and questions: optional, behind one small interface.

    KNOWLEDGE_EMBEDDINGS=none        (default) keyword search only
    KNOWLEDGE_EMBEDDINGS=sarvam      Sarvam's OpenAI-compatible /v2/embeddings (embeddinggemma-2), SARVAM_API_KEY
    KNOWLEDGE_EMBEDDING_MODEL, KNOWLEDGE_EMBEDDING_URL   override the model and base URL

Embeddings let a question match a passage that shares no words with it ("paisa kab tak aayega" vs "payout
schedule"). Keyword search plus the language model rewriting the question covers most of that already, so
embeddings stay off until the evaluation (scripts/kb.py eval) shows they help. Sarvam serves its embedding
model on provisioned throughput, enabled per organisation.
"""
import logging
import math
import os
from typing import Protocol

import httpx

log = logging.getLogger("munshi.knowledge")


class Embedder(Protocol):
    model: str

    def embed(self, texts: list[str]) -> list[list[float]]:
        """One vector per text, in order. Raises on failure."""
        ...


class OpenAICompatEmbedder:
    def __init__(self, base_url: str, model: str, api_key: str | None, header: str = "api-subscription-key",
                 timeout: float = 20.0, batch: int = 16, transport: httpx.BaseTransport | None = None) -> None:
        self.url = base_url.rstrip("/") + "/embeddings"
        self.model, self.api_key, self.header, self.batch = model, api_key, header, batch
        self.client = httpx.Client(timeout=timeout, transport=transport)

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not self.api_key:
            raise RuntimeError("no API key for embeddings")
        out: list[list[float]] = []
        for i in range(0, len(texts), self.batch):
            part = texts[i:i + self.batch]
            r = self.client.post(self.url, headers={self.header: self.api_key},
                                 json={"model": self.model, "input": part})
            r.raise_for_status()
            data = sorted(r.json()["data"], key=lambda d: d["index"])
            if len(data) != len(part):
                raise RuntimeError(f"asked for {len(part)} embeddings, got {len(data)}")
            out += [d["embedding"] for d in data]
        return out


def from_env() -> Embedder | None:
    name = os.getenv("KNOWLEDGE_EMBEDDINGS", "none").strip().lower()
    if name in ("", "none", "off"):
        return None
    if name == "sarvam":
        return OpenAICompatEmbedder(os.getenv("KNOWLEDGE_EMBEDDING_URL", "https://api.sarvam.ai/v2"),
                                    os.getenv("KNOWLEDGE_EMBEDDING_MODEL", "embeddinggemma-2"),
                                    os.getenv("SARVAM_API_KEY"))
    raise ValueError(f"Unknown KNOWLEDGE_EMBEDDINGS {name!r}; use none or sarvam")


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0
