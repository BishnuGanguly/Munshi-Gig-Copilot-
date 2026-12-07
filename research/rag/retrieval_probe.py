"""Offline probe: how far SQLite's built-in full-text search (FTS5, trigram tokenizer) gets on Munshi's own text,
with no model, no network and no new dependency.

    python -m research.rag.retrieval_probe

Two checks:
  1. Example retrieval: index the example phrases of every registry action, then for each labelled case in
     tests/eval/cases.json retrieve the closest example and see whether its action matches the case's intent.
     This measures whether retrieved examples would be *relevant* few-shot hints for the router, not whether
     retrieval could replace the router.
  2. Name matching: misheard area names against a small Bengaluru list, the way a session's area would be
     matched (see docs/design/sessions.md).
"""
import json
import sqlite3
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app.core.actions import REGISTRY  # noqa: E402
from app.text import normalize  # noqa: E402

INTENT_OF = {"log_entries": "log", "query_summary": "query", "get_target_progress": "query", "analyze": "analyze",
             "suggest": "suggest", "help": "help", "set_target": "target", "correct_entry": "correct",
             "delete_entry": "delete"}
HELP_EXAMPLES = ["phir se bolo", "kya kaha", "namaste", "thank you", "tum kya kar sakte ho", "petrol ka rate kya hai",
                 "hello Munshi", "what can you do"]          # `help` has no examples in the registry


def _fts_query(text: str) -> str:
    """OR of the text's 3-letter pieces, quoted, so any shared trigram can match (FTS5 ranks by bm25)."""
    t = " ".join(text.lower().split())
    grams = {t[i:i + 3] for i in range(len(t) - 2)} - {"   "}
    return " OR ".join('"' + g.replace('"', '""') + '"' for g in grams if g.strip())


def build_examples(conn: sqlite3.Connection) -> int:
    conn.execute("CREATE VIRTUAL TABLE ex USING fts5(text, action UNINDEXED, tokenize='trigram')")
    rows = [(e, spec.name) for spec in (REGISTRY.get(n) for n in REGISTRY.names()) for e in (spec.examples or ())]
    rows += [(e, "help") for e in HELP_EXAMPLES]
    conn.executemany("INSERT INTO ex (text, action) VALUES (?, ?)", rows)
    return len(rows)


def probe_examples() -> list[str]:
    conn = sqlite3.connect(":memory:")
    n = build_examples(conn)
    cases = json.loads((ROOT / "tests" / "eval" / "cases.json").read_text(encoding="utf-8"))["cases"]
    hit1 = hit3 = 0
    by_lang: dict[str, list[int]] = {}
    misses = []
    for c in cases:
        q = _fts_query(normalize(c["text"]))
        got = [INTENT_OF.get(a, a) for (a,) in conn.execute(
            "SELECT action FROM ex WHERE ex MATCH ? ORDER BY bm25(ex) LIMIT 3", (q,))] if q else []
        want = c["expect"]["intent"]
        h1, h3 = bool(got) and got[0] == want, want in got
        hit1 += h1
        hit3 += h3
        by_lang.setdefault(c["lang"], [0, 0])
        by_lang[c["lang"]][0] += h1
        by_lang[c["lang"]][1] += 1
        if not h3:
            misses.append(f"{c['text']!r} (want {want}, got {got or 'nothing'})")
    out = [f"Examples indexed: {n}. Cases: {len(cases)} ({dict(Counter(c['expect']['intent'] for c in cases))}).",
           f"Top-1 example has the right intent: {hit1}/{len(cases)} ({100 * hit1 / len(cases):.0f}%).",
           f"Right intent among the top 3: {hit3}/{len(cases)} ({100 * hit3 / len(cases):.0f}%).",
           "Top-1 by language: " + ", ".join(f"{k} {v[0]}/{v[1]}" for k, v in by_lang.items()) + "."]
    out += ["Misses (not in top 3):"] + [f"  - {m}" for m in misses[:12]]
    return out


AREAS = {"Koramangala": ["kora"], "Indiranagar": ["indira nagar"], "HSR Layout": ["hsr", "sector 2"],
         "BTM Layout": ["btm"], "Whitefield": ["white field"], "Marathahalli": ["marathalli"],
         "Jayanagar": ["jaya nagar"], "Bellandur": [], "Electronic City": ["e city", "ecity"]}
HEARD = {"kormangala": "Koramangala", "koramangla": "Koramangala", "kora ke paas": "Koramangala",
         "indra nagar": "Indiranagar", "endiranagar": "Indiranagar", "hsr layout": "HSR Layout",
         "ech es aar": "HSR Layout", "vitfield": "Whitefield", "white feild": "Whitefield",
         "marathhalli": "Marathahalli", "jainagar": "Jayanagar", "belandur": "Bellandur",
         "electronic city": "Electronic City", "ilectronic siti": "Electronic City", "btm": "BTM Layout"}


def probe_names() -> list[str]:
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE VIRTUAL TABLE names USING fts5(alias, area UNINDEXED, tokenize='trigram')")
    conn.executemany("INSERT INTO names VALUES (?, ?)",
                     [(a.lower(), a) for a in AREAS] + [(x, a) for a, xs in AREAS.items() for x in xs])
    ok, wrong = 0, []
    for heard, want in HEARD.items():
        q = _fts_query(heard)
        row = conn.execute("SELECT area FROM names WHERE names MATCH ? ORDER BY bm25(names) LIMIT 1", (q,)).fetchone() if q else None
        got = row[0] if row else None
        ok += got == want
        if got != want:
            wrong.append(f"{heard!r} -> {got} (want {want})")
    return [f"Misheard area names matched: {ok}/{len(HEARD)}."] + [f"  - {w}" for w in wrong]


def main() -> int:
    print("\n".join(["## Example retrieval (FTS5 trigram)", *probe_examples(), "", "## Area names", *probe_names()]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
