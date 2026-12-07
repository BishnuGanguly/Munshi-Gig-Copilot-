"""Hybrid retrieval: several retrievers, fused by rank, then a relevance gate.

    question
      -> content words (stopwords and greetings dropped)       nothing left: nothing to search for
      -> retriever 1: whole words, BM25                          (fts_words)
      -> retriever 2: 3-letter pieces, BM25, for misspellings    (fts_grams)
      -> retriever 3: meaning vectors, cosine                    (only when embeddings are on)
      -> Reciprocal Rank Fusion: score = sum of 1 / (60 + rank) over the retrievers
      -> drop passages from documents that are not published or past their review date
      -> drop passages of state-specific articles that do not apply here (regions.applies)
      -> relevance gate: enough of the question's words must be in the passage (all of them for a one- or
         two-word question), or the meaning must be close
      -> at most MAX_PER_DOC passages per document, best first

Rank fusion needs no score calibration between retrievers, which is why it is the usual way to combine them.
BM25 and fused scores are relative, so they cannot say "this is not relevant at all"; the gate does that with
an absolute measure (word coverage), which is what lets Munshi say "I don't know" instead of answering from
the wrong passage.
"""
import json
import time
from dataclasses import dataclass, field
from datetime import date

from . import regions as R
from . import text as T
from .embeddings import Embedder, cosine
from .store import KnowledgeStore

RRF_K = 60
CANDIDATES = 20
MAX_PER_DOC = 2


@dataclass
class Hit:
    chunk_id: str
    doc_id: str
    title: str
    heading: str
    text: str
    source_name: str
    source_url: str | None
    checked_on: str
    score: float                    # fused rank score
    coverage: float                 # share of the question's content words found in the passage
    similarity: float | None        # cosine, when embeddings are on
    ranks: dict = field(default_factory=dict)    # retriever -> rank (1 = best)
    regions: list = field(default_factory=list)  # the states the article applies in; empty = all of India
    rejected_for: str = ""                       # why it was not used: "gate" or "region"

    def brief(self) -> dict:
        return {"chunk": self.chunk_id, "score": round(self.score, 4), "coverage": round(self.coverage, 2),
                "similarity": None if self.similarity is None else round(self.similarity, 3), "ranks": self.ranks,
                **({"rejected": self.rejected_for} if self.rejected_for else {})}


@dataclass
class Retrieval:
    query: str
    words: list[str]
    regions_named: set
    hits: list[Hit]                 # passed the gate, best first
    rejected: list[Hit]             # retrieved but below the gate (kept for the trace)
    timings: dict


def _words_match(words: list[str]) -> str:
    return " OR ".join('"' + w.replace('"', '""') + '"' for w in words)


def _grams_match(words: list[str], cap: int = 80) -> str:
    grams: list[str] = []
    for w in words:
        if len(w) >= 3:
            grams += [w[i:i + 3] for i in range(len(w) - 2)]
    grams = list(dict.fromkeys(grams))[:cap]
    return " OR ".join('"' + g.replace('"', '""') + '"' for g in grams)


class Retriever:
    def __init__(self, store: KnowledgeStore, embedder: Embedder | None = None, min_coverage: float = 0.5,
                 min_similarity: float = 0.55, serve_stale: bool = False) -> None:
        self.store, self.embedder = store, embedder
        self.min_coverage, self.min_similarity, self.serve_stale = min_coverage, min_similarity, serve_stale

    def search(self, query: str, k: int = 3, today: date | None = None, region: str | None = None) -> Retrieval:
        """`region`: the rider's state, when known (see regions.py for how it limits state-specific articles)."""
        today = today or date.today()
        named = R.mentioned(query)
        t0 = time.perf_counter()
        words = T.content_tokens(query)
        timings: dict[str, int] = {}
        if not words:
            return Retrieval(query, words, named, [], [], {"retrieve_ms": 0})
        ranked: dict[str, list[str]] = {
            "words": self.store.search("fts_words", _words_match(words), CANDIDATES),
            "grams": self.store.search("fts_grams", _grams_match(words), CANDIDATES) if _grams_match(words) else [],
        }
        sims: dict[str, float] = {}
        if self.embedder is not None:
            t = time.perf_counter()
            try:
                qv = self.embedder.embed([query])[0]
                scored = sorted(((cid, cosine(qv, v)) for cid, v in self.store.embeddings(self.embedder.model)),
                                key=lambda x: -x[1])[:CANDIDATES]
                ranked["dense"] = [cid for cid, _ in scored]
                sims = dict(scored)
            except Exception:  # noqa: BLE001 - meaning search is optional; keyword search carries on
                ranked["dense"] = []
            timings["embed_ms"] = int((time.perf_counter() - t) * 1000)

        fused: dict[str, float] = {}
        ranks: dict[str, dict] = {}
        for name, ids in ranked.items():
            for rank, cid in enumerate(ids, 1):
                fused[cid] = fused.get(cid, 0.0) + 1.0 / (RRF_K + rank)
                ranks.setdefault(cid, {})[name] = rank
        rows = self.store.passages(list(fused))
        hits, rejected = [], []
        for cid in sorted(fused, key=lambda c: -fused[c]):
            r = rows.get(cid)
            if not r or r["status"] != "published" or (not self.serve_stale and date.fromisoformat(r["review_by"]) < today):
                continue
            vocab = set(T.tokens(" ".join([r["title"], r["heading"], r["text"], " ".join(json.loads(r["questions"]))])))
            found_words = sum(T.matches(w, vocab) for w in words)
            cov = found_words / len(words)
            if len(words) <= 2 and found_words < len(words):
                cov = min(cov, self.min_coverage - 0.01)     # one or two words: all of them must be there
            hit = Hit(cid, r["doc_id"], r["title"], r["heading"], r["text"], r["source_name"], r["source_url"],
                      r["checked_on"], fused[cid], cov, sims.get(cid), ranks[cid], json.loads(r["regions"] or "[]"))
            relevant = cov >= self.min_coverage or (hit.similarity is not None and hit.similarity >= self.min_similarity)
            if not relevant:
                hit.rejected_for = "gate"
            elif not R.applies(hit.regions, named, region):
                hit.rejected_for = "region"
            (rejected if hit.rejected_for else hits).append(hit)
        per_doc: dict[str, int] = {}
        chosen = []
        for h in hits:
            if per_doc.get(h.doc_id, 0) < MAX_PER_DOC:
                chosen.append(h)
                per_doc[h.doc_id] = per_doc.get(h.doc_id, 0) + 1
            if len(chosen) == k:
                break
        timings["retrieve_ms"] = int((time.perf_counter() - t0) * 1000)
        return Retrieval(query, words, named, chosen, rejected[:5], timings)
