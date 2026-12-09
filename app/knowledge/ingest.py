"""Indexing: documents folder -> validated -> chunked -> only what changed is re-indexed.

Idempotent and incremental: a document whose content hash is unchanged is skipped, a removed file is removed
from the index, and an invalid file is reported and left out without touching the rest. Running it at every
start-up is therefore cheap, and the index always matches the folder.
"""
import logging
from dataclasses import dataclass, field
from pathlib import Path

from . import chunking, documents
from .store import KnowledgeStore

log = logging.getLogger("munshi.knowledge")

CONTENT_DIR = Path(__file__).resolve().parent / "content"


@dataclass
class IngestReport:
    added: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    errors: dict[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors

    def summary(self) -> str:
        return (f"added {len(self.added)}, updated {len(self.updated)}, removed {len(self.removed)}, "
                f"unchanged {len(self.unchanged)}, errors {len(self.errors)}")


def ingest(store: KnowledgeStore, folder: str | Path = CONTENT_DIR) -> IngestReport:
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
    store.finish_run(run, added=len(report.added), updated=len(report.updated), removed=len(report.removed),
                     unchanged=len(report.unchanged), errors=report.errors)
    for name, problem in report.errors.items():
        log.warning("knowledge: %s rejected: %s", name, problem)
    log.info("knowledge ingest: %s", report.summary())
    return report


def _id_from_name(name: str) -> str:
    return Path(name).stem
