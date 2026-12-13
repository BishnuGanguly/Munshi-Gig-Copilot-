"""The knowledge base as one service: question in, checked answer (or a clear "no") out. Never raises.

    question (+ the last general turns, + the rider's state when known)
      -> right after a general question: the model resolves a possible follow-up into a full search query
         ("aur documents?" -> "e-Shram registration documents") and that is searched   (query condensing)
      -> otherwise retrieve with the rider's own words
      -> nothing relevant?  ask the model for an English search query and retrieve again  (adaptive rewrite)
      -> still nothing?     status "no_match": Munshi's usual reply is used
      -> the model answers from the passages; every rule in generation.check must pass
      -> status "answered", with the sources it used; every step is written to the trace table

Everything runs within a time budget (KNOWLEDGE_TIMEOUT seconds, default 10; 0 = none): a rider waiting for a
voice reply should not wait a minute for a general answer. When the budget runs out the status is "timeout"
and Munshi gives its usual reply at once; the late call finishes in the background and is ignored.

Configuration (environment):
    KNOWLEDGE=on|off                 default on
    KNOWLEDGE_DB_PATH                default data/knowledge.db (a separate file from the money database)
    KNOWLEDGE_TOP_K                  passages given to the model, default 3
    KNOWLEDGE_MIN_COVERAGE           share of the question's words a passage must contain, default 0.5
    KNOWLEDGE_SERVE_STALE=1          also serve documents past their review date (default: no)
    KNOWLEDGE_TRACE_QUESTIONS=0      keep traces without the question text
    KNOWLEDGE_TIMEOUT                seconds for the whole answer, default 10; 0 = no limit
"""
import logging
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from dataclasses import dataclass, field
from datetime import date

from app.llm import get_provider
from app.llm.base import LlmProvider
from .generation import Answer, Answerer, QueryRewriter
from .ingest import CONTENT_DIR, IngestReport, ingest
from .retrieval import CALL_FIRST, Retrieval, Retriever
from .store import KnowledgeStore

log = logging.getLogger("munshi.knowledge")

ANSWERED, NO_MATCH, NOT_GENERAL, UNANSWERED, NO_MODEL, ERROR, TIMEOUT = (
    "answered", "no_match", "not_general", "unanswered", "no_model", "error", "timeout")

# Calls that may be slow (the model) run here so they can be abandoned at the deadline. A small pool:
# if every worker is stuck on a slow provider, new work waits, its deadline passes, and the usual reply is used.
_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="knowledge")


class KnowledgeTimeout(Exception):
    pass


class Deadline:
    """Runs steps until a deadline. `seconds` <= 0 means no limit (the step runs in the caller's thread)."""

    def __init__(self, seconds: float) -> None:
        self.end = time.monotonic() + seconds if seconds > 0 else None

    def run(self, fn, *args, **kwargs):
        if self.end is None:
            return fn(*args, **kwargs)
        left = self.end - time.monotonic()
        if left <= 0:
            raise KnowledgeTimeout
        future = _pool.submit(fn, *args, **kwargs)
        try:
            return future.result(timeout=left)
        except FutureTimeout:
            raise KnowledgeTimeout from None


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
    def __init__(self, store: KnowledgeStore, provider: LlmProvider | None,
                 top_k: int = 3, min_coverage: float = 0.5, serve_stale: bool = False,
                 trace_questions: bool = True, timeout: float = 0) -> None:
        self.store, self.provider, self.top_k = store, provider, top_k
        self.retriever = Retriever(store, min_coverage=min_coverage, serve_stale=serve_stale)
        self.trace_questions, self.timeout = trace_questions, timeout

    def ingest(self, folder=CONTENT_DIR) -> IngestReport:
        return ingest(self.store, folder)

    def search(self, question: str, today: date | None = None, region: str | None = None) -> Retrieval:
        return self.retriever.search(question, self.top_k, today, region)

    def answer(self, question: str, today: date | None = None, history: list[dict] | None = None,
               region: str | None = None) -> KnowledgeAnswer:
        """`history`: the recent general turns, oldest first, [{"rider": ..., "munshi": ...}]; given only when the
        message may be a follow-up. `region`: the rider's state id (regions.py), when known."""
        t0 = time.perf_counter()
        timings: dict[str, int] = {}
        trace = {"question": question if self.trace_questions else None, "search_query": None, "candidates": None,
                 "followup": None, "region": region}
        try:
            result = self._answer(question, today, history or [], region, Deadline(self.timeout), timings, trace)
        except KnowledgeTimeout:
            log.warning("knowledge: over the %ss budget; using the usual reply", self.timeout)
            result = KnowledgeAnswer(TIMEOUT, warnings=["knowledge_timeout"])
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

    def _rewrite(self, question: str, history: list[dict], deadline: Deadline, timings: dict):
        t = time.perf_counter()
        try:
            return deadline.run(QueryRewriter(self.provider).rewrite, question, history)
        finally:
            timings["rewrite_ms"] = int((time.perf_counter() - t) * 1000)

    def _answer(self, question: str, today, history: list[dict], region, deadline: Deadline, timings: dict,
                trace: dict) -> KnowledgeAnswer:
        def search(q: str) -> Retrieval:
            r = deadline.run(self.search, q, today, region)
            for name, ms in r.timings.items():
                timings[name] = timings.get(name, 0) + ms
            return r

        meaning = None                      # the follow-up resolved with the conversation, when it was one
        if history and self.provider is not None:
            # Right after a general question: the message may be a follow-up whose own words find the wrong
            # article, or none. Resolve it first (one model call, only on these turns).
            rw = self._rewrite(question, history, deadline, timings)
            if rw is not None and not rw.general:
                trace["candidates"] = []
                return KnowledgeAnswer(NOT_GENERAL)
            trace["followup"] = bool(rw and rw.followup)
            query = rw.query if rw is not None and rw.query else question
            found = search(query)
            trace["search_query"] = query if self.trace_questions else None
            if rw is not None and rw.followup and rw.query:
                meaning = rw.query
            elif not found.hits and query != question:
                found = search(question)
                trace["search_query"] = question if self.trace_questions else None
        else:
            history = []
            found = search(question)
            trace["search_query"] = question if self.trace_questions else None
            if not found.hits and self.provider is not None and found.words:
                # A question in an Indian script finds nothing by its own words (the articles are English), so
                # the rewritten query is searched even when the model also called it "not general": live eval, a
                # Gujarati e-Shram question was marked so and went unanswered. A message that really is not a
                # knowledge question finds no article, or the answer step declines it.
                rw = self._rewrite(question, [], deadline, timings)
                if rw is not None and rw.query:
                    found = search(rw.query)
                    trace["search_query"] = rw.query if self.trace_questions else None
                if rw is not None and not rw.general and not found.hits:
                    trace["candidates"] = []
                    return KnowledgeAnswer(NOT_GENERAL)
        trace["candidates"] = [h.brief() for h in found.hits + found.rejected]
        if not found.hits:
            return KnowledgeAnswer(NO_MATCH)
        if self.provider is None:
            return KnowledgeAnswer(NO_MODEL)
        t = time.perf_counter()
        ans = deadline.run(Answerer(self.provider).answer, question, found.hits, history if meaning else None, meaning)
        timings["generate_ms"] = int((time.perf_counter() - t) * 1000)
        cited = ans.cited
        if not ans.ok:
            log.warning("knowledge: answer rejected: %s | model said: %r", ans.problem, ans.raw[:300])
            warning = f"knowledge_answer_rejected: {ans.problem}"
            first = found.hits[0]
            if first.doc_id not in CALL_FIRST:
                return KnowledgeAnswer(UNANSWERED, warnings=[warning])
            # An emergency must never end in "I don't know": live, a rejected answer left "ambulance ka number"
            # with Munshi's usual reply. The call-first passage is vetted and short: it is said as written.
            ans = Answer(True, first.text, "en-IN", [first])
            cited = [first]
            warning += "; said the call-first passage as written"
            return self._answered(ans, cited, [warning])
        return self._answered(ans, cited, [])

    @staticmethod
    def _answered(ans, cited, warnings: list[str]) -> "KnowledgeAnswer":
        sources, seen = [], set()
        for h in cited:
            if h.doc_id not in seen:
                seen.add(h.doc_id)
                sources.append({"id": h.doc_id, "title": h.title, "source_name": h.source_name,
                                "source_url": h.source_url, "checked_on": h.checked_on})
        return KnowledgeAnswer(ANSWERED, ans.answer, ans.language, sources, warnings=warnings)

    def status(self) -> dict:
        s = self.store.stats()
        ready = s["published"] > 0
        return {"ready": ready, "documents": s["published"], "passages": s["chunks"],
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
             "KNOWLEDGE_TRACE_QUESTIONS", "KNOWLEDGE_TIMEOUT", "BRAIN", "SARVAM_API_KEY", "BRAIN_MODEL",
             "BRAIN_BASE_URL", "BRAIN_API_KEY")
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
                    top_k=int(os.getenv("KNOWLEDGE_TOP_K", "3")),
                    min_coverage=float(os.getenv("KNOWLEDGE_MIN_COVERAGE", "0.5")),
                    serve_stale=_flag("KNOWLEDGE_SERVE_STALE", "0"),
                    trace_questions=_flag("KNOWLEDGE_TRACE_QUESTIONS", "1"),
                    timeout=float(os.getenv("KNOWLEDGE_TIMEOUT", "10")))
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
