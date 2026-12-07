"""The knowledge index: its own SQLite file, apart from the riders' money database.

The Markdown documents are the source of truth; this index is derived from them and can be deleted and rebuilt
at any time. A change of SCHEMA_VERSION therefore simply rebuilds it.

Tables
    documents    one row per document: metadata and its content hash (to skip unchanged documents)
    chunks       the passages that are searched and quoted
    fts_words    full-text index by whole words (any script), ranked by BM25
    fts_grams    full-text index by 3-letter pieces, for misspelt and mis-transcribed words
    embeddings   optional meaning vectors per passage, keyed by the passage hash and the model
    ingest_runs  what each indexing run added, changed, removed or rejected
    traces       one row per question: what was searched, found, answered, and how long each step took
"""
import json
import sqlite3
import threading
import time
from array import array
from pathlib import Path

from .chunking import Chunk
from .documents import Document

SCHEMA_VERSION = "2"
KEPT_ON_REBUILD = ("traces", "ingest_runs")      # history, not derived from the articles
MAX_TRACES = 5000

_SCHEMA = """
CREATE TABLE IF NOT EXISTS kb_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY, title TEXT NOT NULL, status TEXT NOT NULL, source_name TEXT NOT NULL, source_url TEXT,
    checked_on TEXT NOT NULL, review_by TEXT NOT NULL, tags TEXT NOT NULL, questions TEXT NOT NULL,
    path TEXT, content_hash TEXT NOT NULL, indexed_at TEXT NOT NULL, regions TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS chunks (
    id TEXT PRIMARY KEY, doc_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    ord INTEGER NOT NULL, heading TEXT NOT NULL, text TEXT NOT NULL, hash TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chunks_doc ON chunks (doc_id, ord);
CREATE VIRTUAL TABLE IF NOT EXISTS fts_words USING fts5(
    chunk_id UNINDEXED, title, heading, body, questions, tokenize = 'unicode61 remove_diacritics 2');
CREATE VIRTUAL TABLE IF NOT EXISTS fts_grams USING fts5(
    chunk_id UNINDEXED, title, heading, body, questions, tokenize = 'trigram');
CREATE TABLE IF NOT EXISTS embeddings (
    chunk_id TEXT NOT NULL, model TEXT NOT NULL, hash TEXT NOT NULL, dim INTEGER NOT NULL, vector BLOB NOT NULL,
    PRIMARY KEY (chunk_id, model)
);
CREATE TABLE IF NOT EXISTS ingest_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT, started_at TEXT NOT NULL, finished_at TEXT,
    added INTEGER DEFAULT 0, updated INTEGER DEFAULT 0, removed INTEGER DEFAULT 0, unchanged INTEGER DEFAULT 0,
    embedded INTEGER DEFAULT 0, errors TEXT
);
CREATE TABLE IF NOT EXISTS traces (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, question TEXT, search_query TEXT, status TEXT NOT NULL,
    candidates TEXT, cited TEXT, answer TEXT, language TEXT, timings TEXT, warnings TEXT,
    followup INTEGER, region TEXT
);
"""


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


class KnowledgeStore:
    """Thread-safe: one connection, guarded by a lock (the knowledge index is small and reads are fast)."""

    def __init__(self, path: str = ":memory:") -> None:
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.lock = threading.RLock()
        self.conn = sqlite3.connect(path, check_same_thread=False, timeout=10)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys=ON")
        if path != ":memory:":
            self.conn.execute("PRAGMA journal_mode=WAL")
        self._ensure_schema()

    def _ensure_schema(self) -> None:
        with self.lock, self.conn:
            self.conn.execute("CREATE TABLE IF NOT EXISTS kb_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            row = self.conn.execute("SELECT value FROM kb_meta WHERE key = 'schema_version'").fetchone()
            if row and row["value"] != SCHEMA_VERSION:
                # The index is derived from the articles: drop it and rebuild. Traces and ingest runs are history,
                # so they are kept (and given any new columns below).
                for (name,) in self.conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' "
                        "AND name NOT LIKE 'fts_%\\_%' ESCAPE '\\'").fetchall():
                    if name not in KEPT_ON_REBUILD:
                        self.conn.execute(f'DROP TABLE IF EXISTS "{name}"')
            self.conn.executescript(_SCHEMA)
            cols = {r["name"] for r in self.conn.execute("PRAGMA table_info(traces)")}
            for col, kind in (("followup", "INTEGER"), ("region", "TEXT")):
                if col not in cols:
                    self.conn.execute(f"ALTER TABLE traces ADD COLUMN {col} {kind}")
            self.conn.execute("INSERT OR REPLACE INTO kb_meta VALUES ('schema_version', ?)", (SCHEMA_VERSION,))

    # ------------------------------------------------------------------ writing
    def document_hashes(self) -> dict[str, str]:
        with self.lock:
            return {r["id"]: r["content_hash"] for r in self.conn.execute("SELECT id, content_hash FROM documents")}

    def upsert_document(self, doc: Document, chunks: list[Chunk]) -> None:
        """Replace a document and all its passages in one transaction."""
        questions = "\n".join(doc.questions)
        with self.lock, self.conn:
            self._delete(doc.id)
            self.conn.execute(
                "INSERT INTO documents VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (doc.id, doc.title, doc.status, doc.source_name, doc.source_url, doc.checked_on.isoformat(),
                 doc.review_by.isoformat(), json.dumps(doc.tags), json.dumps(doc.questions, ensure_ascii=False),
                 doc.path, doc.content_hash, _now(), json.dumps(doc.regions)))
            for c in chunks:
                self.conn.execute("INSERT INTO chunks VALUES (?,?,?,?,?,?)", (c.id, c.doc_id, c.ord, c.heading, c.text, c.hash))
                row = (c.id, doc.title, c.heading, c.text, questions)
                self.conn.execute("INSERT INTO fts_words VALUES (?,?,?,?,?)", row)
                self.conn.execute("INSERT INTO fts_grams VALUES (?,?,?,?,?)", row)

    def _delete(self, doc_id: str) -> None:
        ids = [r["id"] for r in self.conn.execute("SELECT id FROM chunks WHERE doc_id = ?", (doc_id,))]
        for table in ("fts_words", "fts_grams"):
            self.conn.executemany(f"DELETE FROM {table} WHERE chunk_id = ?", [(i,) for i in ids])
        self.conn.executemany("DELETE FROM embeddings WHERE chunk_id = ?", [(i,) for i in ids])
        self.conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))     # chunks go with it (cascade)

    def delete_document(self, doc_id: str) -> None:
        with self.lock, self.conn:
            self._delete(doc_id)

    def chunks_missing_embeddings(self, model: str) -> list[sqlite3.Row]:
        with self.lock:
            return self.conn.execute(
                "SELECT c.id, c.hash, c.heading, c.text, d.title FROM chunks c JOIN documents d ON d.id = c.doc_id "
                "LEFT JOIN embeddings e ON e.chunk_id = c.id AND e.model = ? AND e.hash = c.hash "
                "WHERE e.chunk_id IS NULL ORDER BY c.id", (model,)).fetchall()

    def save_embedding(self, chunk_id: str, model: str, chunk_hash: str, vector: list[float]) -> None:
        with self.lock, self.conn:
            self.conn.execute("INSERT OR REPLACE INTO embeddings VALUES (?,?,?,?,?)",
                              (chunk_id, model, chunk_hash, len(vector), array("f", vector).tobytes()))

    def embeddings(self, model: str) -> list[tuple[str, list[float]]]:
        with self.lock:
            rows = self.conn.execute(
                "SELECT e.chunk_id, e.vector FROM embeddings e JOIN chunks c ON c.id = e.chunk_id AND c.hash = e.hash "
                "WHERE e.model = ?", (model,)).fetchall()
        out = []
        for r in rows:
            a = array("f")
            a.frombytes(r["vector"])
            out.append((r["chunk_id"], a.tolist()))
        return out

    def start_run(self) -> int:
        with self.lock, self.conn:
            return self.conn.execute("INSERT INTO ingest_runs (started_at) VALUES (?)", (_now(),)).lastrowid

    def finish_run(self, run_id: int, **counts) -> None:
        errors = counts.pop("errors", None)
        sets = ", ".join(f"{k} = ?" for k in counts)
        with self.lock, self.conn:
            self.conn.execute(f"UPDATE ingest_runs SET finished_at = ?, errors = ?{', ' + sets if sets else ''} WHERE id = ?",
                              (_now(), json.dumps(errors or {}, ensure_ascii=False), *counts.values(), run_id))

    def record_trace(self, **t) -> int:
        """One question's journey. Old traces are pruned so the file stays small."""
        def j(v):
            return None if v is None else json.dumps(v, ensure_ascii=False, default=str)
        with self.lock, self.conn:
            trace_id = self.conn.execute(
                "INSERT INTO traces (at, question, search_query, status, candidates, cited, answer, language, timings, "
                "warnings, followup, region) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (_now(), t.get("question"), t.get("search_query"), t["status"], j(t.get("candidates")),
                 j(t.get("cited")), t.get("answer"), t.get("language"), j(t.get("timings")), j(t.get("warnings")),
                 None if t.get("followup") is None else int(t["followup"]), t.get("region"))).lastrowid
            self.conn.execute("DELETE FROM traces WHERE id <= ?", (trace_id - MAX_TRACES,))
        return trace_id

    # ------------------------------------------------------------------ reading
    def search(self, table: str, match: str, limit: int) -> list[str]:
        """Chunk ids by BM25 rank. Title and the riders' phrasings weigh more than the body."""
        assert table in ("fts_words", "fts_grams")
        with self.lock:
            try:
                rows = self.conn.execute(
                    f"SELECT chunk_id FROM {table} WHERE {table} MATCH ? ORDER BY bm25({table}, 0, 3.0, 2.0, 1.0, 2.5) "
                    "LIMIT ?", (match, limit)).fetchall()
            except sqlite3.OperationalError:          # a query FTS5 cannot parse: treat as no match
                return []
        return [r["chunk_id"] for r in rows]

    def passages(self, chunk_ids: list[str]) -> dict[str, dict]:
        if not chunk_ids:
            return {}
        q = ",".join("?" * len(chunk_ids))
        with self.lock:
            rows = self.conn.execute(
                f"SELECT c.id, c.doc_id, c.heading, c.text, d.title, d.status, d.source_name, d.source_url, "
                f"d.checked_on, d.review_by, d.questions, d.regions FROM chunks c JOIN documents d ON d.id = c.doc_id "
                f"WHERE c.id IN ({q})", chunk_ids).fetchall()
        return {r["id"]: dict(r) for r in rows}

    def stats(self) -> dict:
        with self.lock:
            one = lambda sql: self.conn.execute(sql).fetchone()[0]  # noqa: E731
            last = self.conn.execute("SELECT * FROM ingest_runs ORDER BY id DESC LIMIT 1").fetchone()
            return {"documents": one("SELECT COUNT(*) FROM documents"),
                    "published": one("SELECT COUNT(*) FROM documents WHERE status = 'published'"),
                    "chunks": one("SELECT COUNT(*) FROM chunks"),
                    "embedded": one("SELECT COUNT(DISTINCT chunk_id) FROM embeddings"),
                    "traces": one("SELECT COUNT(*) FROM traces"),
                    "last_ingest": dict(last) if last else None}

    def recent_traces(self, n: int = 20) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.conn.execute("SELECT * FROM traces ORDER BY id DESC LIMIT ?", (n,))]
