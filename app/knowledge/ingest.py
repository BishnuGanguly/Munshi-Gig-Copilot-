"""Indexing: documents folder -> validated -> chunked -> only what changed is re-indexed -> optional embeddings.

Idempotent and incremental: a document whose content hash is unchanged is skipped, a removed file is removed
from the index, and an invalid file is reported and left out without touching the rest. Running it at every
start-up is therefore cheap, and the index always matches the folder.
"""
import logging
from dataclasses import dataclass, field
from pathlib import Path

from . import chunking, documents
from .embeddings import Embedder
from .store import KnowledgeStore

log = logging.getLogger("munshi.knowledge")

CONTENT_DIR = Path(__file__).resolve().parent / "content"


@dataclass
class IngestReport:
    added: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    embedded: int = 0
    errors: dict[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors

    def summary(self) -> str:
        return (f"added {len(self.added)}, updated {len(self.updated)}, removed {len(self.removed)}, "
                f"unchanged {len(self.unchanged)}, embedded {self.embedded}, errors {len(self.errors)}")


def ingest(store: KnowledgeStore, folder: str | Path = CONTENT_DIR, embedder: Embedder | None = None) -> IngestReport:
    report = IngestReport()
    run = store.start_run()
    loaded = documents.load_dir(folder)
    report.errors.update(loaded.errors)
    known = store.document_hashes()
    present = set()
    for doc in loaded.documents:
        present.add(doc.id)
        if known.get(doc.id) == doc.content_hash:
            report.unchanged.append(doc.id)
            continue
        store.upsert_document(doc, chunking.chunk(doc))
        (report.updated if doc.id in known else report.added).append(doc.id)
    # A file that is now invalid keeps nothing in the index: serving its old version would hide the problem.
    invalid_ids = {_id_from_name(n) for n in loaded.errors}
    for doc_id in known:
        if doc_id not in present:
            store.delete_document(doc_id)
            report.removed.append(doc_id)
            if doc_id in invalid_ids:
                log.warning("knowledge: %s removed from the index until its file is fixed", doc_id)
    if embedder is not None:
        report.embedded = embed_missing(store, embedder, report)
    store.finish_run(run, added=len(report.added), updated=len(report.updated), removed=len(report.removed),
                     unchanged=len(report.unchanged), embedded=report.embedded, errors=report.errors)
    for name, problem in report.errors.items():
        log.warning("knowledge: %s rejected: %s", name, problem)
    log.info("knowledge ingest: %s", report.summary())
    return report


def _id_from_name(name: str) -> str:
    return Path(name).stem


def embed_missing(store: KnowledgeStore, embedder: Embedder, report: IngestReport | None = None) -> int:
    """Embed passages that have no vector for this model (or whose text changed). A failure leaves search
    working on keywords alone; it never fails the ingest."""
    rows = store.chunks_missing_embeddings(embedder.model)
    if not rows:
        return 0
    try:
        vectors = embedder.embed([f"{r['title']}. {r['heading']}. {r['text']}" for r in rows])
    except Exception as exc:  # noqa: BLE001 - any provider failure degrades to keyword search
        log.warning("knowledge: embeddings unavailable (%s: %s); keyword search only", type(exc).__name__, exc)
        if report is not None:
            report.errors["(embeddings)"] = f"{type(exc).__name__}: {exc}"
        return 0
    for r, v in zip(rows, vectors):
        store.save_embedding(r["id"], embedder.model, r["hash"], v)
    return len(rows)
