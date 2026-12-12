"""Check every knowledge article against its live source: the page still loads, and still says what we rely on.

    python scripts/kb_sources.py [--json out.json] [--show ARTICLE_ID:WORD ...]

For each article with a source_url: fetch it (HTML, or a PDF's text when pypdf is installed) and look for each
of its `source_terms` (case-insensitive; "3,000" matches 3000). Results:

    ok          the page loaded and has every term
    missing     the page loaded but some terms are gone: the source changed, so re-check the article
    unreadable  the page could not be fetched or read (blocked, moved, down): check it by hand

Exit status 1 only for `missing`: a government site refusing a robot is common and says nothing about the
facts, but a page that no longer states them does. Runs on GitHub Actions (kb-sources.yml), which can reach
the government sites this project's development sandbox cannot.
"""
import argparse
import html
import io
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.knowledge import documents
from app.knowledge.ingest import CONTENT_DIR

UA = "Mozilla/5.0 (compatible; munshi-kb-source-check/1.0)"


def squash(text: str) -> str:
    text = re.sub(r"(?<=\d)[, ](?=\d)", "", text)
    return " ".join(text.lower().split())


def page_text(url: str, timeout: float = 30) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/pdf,*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as res:
        body, kind = res.read(), res.headers.get("Content-Type", "")
    if "pdf" in kind or body[:4] == b"%PDF":
        from pypdf import PdfReader  # only the PDF sources need it
        return " ".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(body)).pages)
    text = body.decode("utf-8", "replace")
    text = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", text)
    return html.unescape(re.sub(r"<[^>]+>", " ", text))


def _near(term: str, text: str, per_word: int = 2) -> list[str]:
    """What the page says around each part of a missing term ("cent" of "five per cent", "jay" of "PM-JAY"), to
    see whether the fact changed or is only worded differently."""
    parts = {p for p in re.split(r"[^a-z0-9]+", squash(term)) if len(p) >= 3}
    out = []
    for part in sorted(parts, key=len, reverse=True):
        for m in list(re.finditer(re.escape(part), text))[:per_word]:
            out.append(f"[{part}] " + text[max(0, m.start() - 100):m.end() + 100])
    return out[:6]


def check(doc) -> dict:
    row = {"id": doc.id, "url": doc.source_url, "terms": doc.source_terms}
    try:
        try:
            text = squash(page_text(doc.source_url))
        except (urllib.error.URLError, OSError):     # government sites are slow at times: one more try
            text = squash(page_text(doc.source_url, timeout=60))
    except (urllib.error.URLError, OSError, ValueError, ImportError) as exc:
        return row | {"result": "unreadable", "detail": f"{type(exc).__name__}: {exc}"[:200]}
    if len(text) < 200:
        return row | {"result": "unreadable", "detail": f"only {len(text)} characters of text (a script-built page?)"}
    missing = [t for t in doc.source_terms if squash(t) not in text]
    if missing:      # what the page says near each missing term's first word, to see whether it changed or moved
        row["near"] = [snippet for t in missing for snippet in _near(t, text)]
    return row | ({"result": "missing", "detail": f"not on the page: {missing}"} if missing
                  else {"result": "ok", "detail": f"{len(doc.source_terms)} terms found"})


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    ap.add_argument("--show", nargs="*", default=[],
                    help="print the page text around every WORD on ARTICLE_ID's source page, to re-check a fact")
    args = ap.parse_args()
    loaded = documents.load_dir(CONTENT_DIR)
    by_id = {d.id: d for d in loaded.documents}
    for item in args.show:
        doc_id, _, word = item.partition(":")
        try:
            text = squash(page_text(by_id[doc_id].source_url))
        except Exception as exc:  # noqa: BLE001 - a debugging aid; report and go on
            print(f"show {item}: {type(exc).__name__}: {exc}")
            continue
        for m in re.finditer(re.escape(squash(word)), text):
            print(f"show {item}: ... {text[max(0, m.start() - 200):m.end() + 200]} ...")
    rows = [check(d) for d in loaded.documents if d.source_url]
    for r in rows:
        print(f"{r['result']:<10} {r['id']:<30} {r['detail']}")
        for snippet in r.get("near", []):
            print(f"{'':<10} ... {snippet} ...")
    if args.json:
        Path(args.json).write_text(json.dumps(rows, indent=1), encoding="utf-8")
    return 1 if any(r["result"] == "missing" for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
