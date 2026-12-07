"""Splitting documents into the passages that are searched and quoted.

Each `## ` section is one passage; a long section is split at paragraph breaks, with the previous paragraph
repeated at the start of the next piece so no fact is cut off from its context. Every passage carries its
document title and section heading ("contextual headers"), because a paragraph alone ("Registration is
free.") does not say what it is about.
"""
import hashlib
import re
from dataclasses import dataclass

from .documents import Document

MAX_CHARS = 900


@dataclass
class Chunk:
    id: str             # "<document id>#<n>", stable while the document's sections stay in order
    doc_id: str
    ord: int
    heading: str
    text: str

    @property
    def hash(self) -> str:
        return hashlib.sha256(f"{self.heading}\x1f{self.text}".encode()).hexdigest()


def _sections(body: str) -> list[tuple[str, str]]:
    parts = re.split(r"^##\s+(.+?)\s*$", body, flags=re.M)
    out = []
    if parts[0].strip():
        out.append(("", parts[0].strip()))
    for i in range(1, len(parts), 2):
        text = parts[i + 1].strip() if i + 1 < len(parts) else ""
        if text:
            out.append((parts[i].strip(), text))
    return out


def _split(text: str, max_chars: int) -> list[str]:
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    pieces, cur = [], []
    for p in paras:
        if cur and len("\n\n".join(cur + [p])) > max_chars:
            pieces.append("\n\n".join(cur))
            cur = [cur[-1]] if len(cur[-1]) + len(p) <= max_chars else []   # overlap: one paragraph
        cur.append(p)
    if cur:
        pieces.append("\n\n".join(cur))
    return pieces


def chunk(doc: Document, max_chars: int = MAX_CHARS) -> list[Chunk]:
    out: list[Chunk] = []
    for heading, text in _sections(doc.body):
        for piece in _split(text, max_chars):
            out.append(Chunk(f"{doc.id}#{len(out) + 1}", doc.id, len(out) + 1, heading, piece))
    return out
