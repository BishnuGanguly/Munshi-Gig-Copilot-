"""The knowledge base as one service: question in, checked answer (or a clear "no") out. Never raises.

    question
      -> retrieve with the rider's own words
      -> nothing relevant?  ask the model for an English search query and retrieve again  (adaptive rewrite)
      -> still nothing?     status "no_match": Munshi's usual reply is used
      -> the model answers from the passages; every rule in generation.check must pass
      -> status "answered", with the sources it used; every step is written to the trace table

Configuration (environment):
    KNOWLEDGE=on|off                 default on
    KNOWLEDGE_DB_PATH                default data/knowledge.db (a separate file from the money database)
    KNOWLEDGE_TOP_K                  passages given to the model, default 3
    KNOWLEDGE_MIN_COVERAGE           share of the question's words a passage must contain, default 0.5
    KNOWLEDGE_SERVE_STALE=1          also serve documents past their review date (default: no)
    KNOWLEDGE_TRACE_QUESTIONS=0      keep traces without the question text
    KNOWLEDGE_EMBEDDINGS             see embeddings.py
"""
import logging
import os
import threading
import time
from dataclasses import dataclass, field
from datetime import date

from app.llm import get_provider
from app.llm.base import LlmProvider
from . import embeddings as E
from .generation import Answerer, QueryRewriter
from .ingest import CONTENT_DIR, IngestReport, ingest
from .retrieval import Retrieval, Retriever
from .store import KnowledgeStore

log = logging.getLogger("munshi.knowledge")

ANSWERED, NO_MATCH, NOT_GENERAL, UNANSWERED, NO_MODEL, ERROR = (
    "answered", "no_match", "not_general", "unanswered", "no_model", "error")


@dataclass
class KnowledgeAnswer:
    status: str
    reply: str = ""
    language: str = "en-IN"
    sources: list[dict] = field(default_factory=list)     # [{id, title, source_name, source_url, checked_on}]
    trace_id: int | None = None
    warnings: list[str] = field(default_factory=list)

    @property
    def answered(self) -> bool:
        return self.status == ANSWERED


def _flag(name: str, default: str) -> bool:
    return os.getenv(name, default).strip().lower() in ("1", "on", "true", "yes")


class KnowledgeService:
    def __init__(self, store: KnowledgeStore, provider: LlmProvider | None, embedder: E.Embedder | None = None,
                 top_k: int = 3, min_coverage: float = 0.5, serve_stale: bool = False,
                 trace_questions: bool = True) -> None:
        self.store, self.provider, self.embedder, self.top_k = store, provider, embedder, top_k
        self.retriever = Retriever(store, embedder, min_coverage=min_coverage, serve_stale=serve_stale)
        self.trace_questions = trace_questions

    def ingest(self, folder=CONTENT_DIR) -> IngestReport:
        return ingest(self.store, folder, self.embedder)

    def search(self, question: str, today: date | None = None) -> Retrieval:
        return self.retriever.search(question, self.top_k, today)

    def answer(self, question: str, today: date | None = None) -> KnowledgeAnswer:
        t0 = time.perf_counter()
        timings: dict[str, int] = {}
        trace = {"question": question if self.trace_questions else None, "search_query": None, "candidates": None}
        try:
            result = self._answer(question, today, timings, trace)
        except Exception as exc:  # noqa: BLE001 - the knowledge base must never break a conversation
            log.exception("knowledge: failed")
            result = KnowledgeAnswer(ERROR, warnings=[f"knowledge_error: {type(exc).__name__}"])
        timings["total_ms"] = int((time.perf_counter() - t0) * 1000)
        try:
            result.trace_id = self.store.record_trace(
                status=result.status, answer=result.reply or None, language=result.language if result.reply else None,
                cited=[s["id"] for s in result.sources], timings=timings, warnings=result.warnings, **trace)
        except Exception:  # noqa: BLE001
            log.exception("knowledge: could not record the trace")
        log.info("knowledge status=%s sources=%s timings=%s", result.status, [s["id"] for s in result.sources], timings)
        return result

    def _answer(self, question: str, today, timings: dict, trace: dict) -> KnowledgeAnswer:
        found = self.search(question, today)
        timings.update(found.timings)
        trace["search_query"] = question if self.trace_questions else None
        if not found.hits and self.provider is not None and found.words:
            t = time.perf_counter()
            rw = QueryRewriter(self.provider).rewrite(question)
            timings["rewrite_ms"] = int((time.perf_counter() - t) * 1000)
            if rw is not None and not rw.general:
                trace["candidates"] = []
                return KnowledgeAnswer(NOT_GENERAL)
            if rw is not None and rw.query:
                found = self.search(rw.query, today)
                trace["search_query"] = rw.query
        trace["candidates"] = [h.brief() for h in found.hits] + [dict(h.brief(), rejected=True) for h in found.rejected]
        if not found.hits:
            return KnowledgeAnswer(NO_MATCH)
        if self.provider is None:
            return KnowledgeAnswer(NO_MODEL)
        t = time.perf_counter()
        ans = Answerer(self.provider).answer(question, found.hits)
        timings["generate_ms"] = int((time.perf_counter() - t) * 1000)
        if not ans.ok:
            log.warning("knowledge: answer rejected: %s | model said: %r", ans.problem, ans.raw[:300])
            return KnowledgeAnswer(UNANSWERED, warnings=[f"knowledge_answer_rejected: {ans.problem}"])
        sources, seen = [], set()
        for h in ans.cited:
            if h.doc_id not in seen:
                seen.add(h.doc_id)
                sources.append({"id": h.doc_id, "title": h.title, "source_name": h.source_name,
                                "source_url": h.source_url, "checked_on": h.checked_on})
        return KnowledgeAnswer(ANSWERED, ans.answer, ans.language, sources)

    def status(self) -> dict:
        s = self.store.stats()
        ready = s["published"] > 0
        return {"ready": ready, "documents": s["published"], "passages": s["chunks"],
                "embeddings": self.embedder.model if self.embedder else None,
                "message": (f"Knowledge base: {s['published']} articles." if ready
                            else "Knowledge base: no articles indexed.")}


# ------------------------------------------------------------------ the app's instance
_lock = threading.Lock()
_service: KnowledgeService | None = None
_config: tuple | None = None


def enabled() -> bool:
    return _flag("KNOWLEDGE", "on")


def _config_key() -> tuple:
    names = ("KNOWLEDGE_DB_PATH", "KNOWLEDGE_TOP_K", "KNOWLEDGE_MIN_COVERAGE", "KNOWLEDGE_SERVE_STALE",
             "KNOWLEDGE_TRACE_QUESTIONS", "KNOWLEDGE_EMBEDDINGS", "KNOWLEDGE_EMBEDDING_MODEL", "BRAIN", "SARVAM_API_KEY")
    return tuple(os.getenv(n) for n in names)


def get_service() -> KnowledgeService | None:
    """The configured service, built (and its index brought up to date) on first use; None when switched off.
    Rebuilt if the configuration changes. Indexing failures are logged, never raised."""
    global _service, _config
    if not enabled():
        return None
    with _lock:
        if _service is None or _config != _config_key():
            try:
                svc = KnowledgeService(
                    KnowledgeStore(os.getenv("KNOWLEDGE_DB_PATH", "data/knowledge.db")), get_provider(),
                    E.from_env(), top_k=int(os.getenv("KNOWLEDGE_TOP_K", "3")),
                    min_coverage=float(os.getenv("KNOWLEDGE_MIN_COVERAGE", "0.5")),
                    serve_stale=_flag("KNOWLEDGE_SERVE_STALE", "0"),
                    trace_questions=_flag("KNOWLEDGE_TRACE_QUESTIONS", "1"))
                svc.ingest()
            except Exception:  # noqa: BLE001
                log.exception("knowledge: could not start; general questions get the usual reply")
                return None
            _service, _config = svc, _config_key()
        return _service


def reset() -> None:
    """Forget the app's instance (tests, or after changing configuration by hand)."""
    global _service, _config
    with _lock:
        _service, _config = None, None
