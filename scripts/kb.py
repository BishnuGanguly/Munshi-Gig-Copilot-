"""Operate the knowledge base from the terminal.

    uv run python scripts/kb.py ingest                 index app/knowledge/content (only changed articles)
    uv run python scripts/kb.py ingest --check         validate the articles only; exit 1 if any is invalid
    uv run python scripts/kb.py search "e-Shram card kaise banaye"     what retrieval finds, with scores
    uv run python scripts/kb.py ask "e-Shram card kaise banaye"        the full answer (needs BRAIN=sarvam and a key)
    uv run python scripts/kb.py search "welfare board kya hai" --region Bengaluru    as a rider in Karnataka
    uv run python scripts/kb.py eval [--min-hit3 0.9]  retrieval metrics on tests/eval/knowledge_cases.json
    uv run python scripts/kb.py stats                  what is indexed, and the last ingest
    uv run python scripts/kb.py traces [-n 10]         the latest questions: what was searched, found, answered

Uses KNOWLEDGE_DB_PATH (default data/knowledge.db). `eval` and `ingest --check` use a throwaway in-memory
index, so they never touch the app's.
"""
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import get_settings  # noqa: E402  (loads .env)
from app.knowledge import documents  # noqa: E402
from app.knowledge.evaluation import evaluate  # noqa: E402
from app.knowledge.generation import QueryRewriter  # noqa: E402
from app.knowledge.ingest import CONTENT_DIR, ingest  # noqa: E402
from app.knowledge.service import KnowledgeService  # noqa: E402
from app.knowledge.store import KnowledgeStore  # noqa: E402
from app.knowledge import embeddings, regions  # noqa: E402
from app.llm import get_provider  # noqa: E402


def _service(path: str) -> KnowledgeService:
    return KnowledgeService(KnowledgeStore(path), get_provider(), embeddings.from_env(),
                            top_k=int(os.getenv("KNOWLEDGE_TOP_K", "3")),
                            min_coverage=float(os.getenv("KNOWLEDGE_MIN_COVERAGE", "0.5")),
                            timeout=float(os.getenv("KNOWLEDGE_TIMEOUT", "10")))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("ingest")
    p.add_argument("--check", action="store_true")
    p.add_argument("--folder", default=str(CONTENT_DIR))
    for name in ("search", "ask"):
        p = sub.add_parser(name)
        p.add_argument("question")
        p.add_argument("--region", help="the rider's state or city, e.g. karnataka or Bengaluru")
    p = sub.add_parser("eval")
    p.add_argument("--min-hit3", type=float, default=0.0, help="exit 1 below this share (for CI)")
    p.add_argument("--rewrite", action="store_true", help="use the model's search query for other scripts")
    sub.add_parser("stats")
    sub.add_parser("traces").add_argument("-n", type=int, default=10)
    args = ap.parse_args()
    get_settings()
    path = os.getenv("KNOWLEDGE_DB_PATH", "data/knowledge.db")

    if args.cmd == "ingest" and args.check:
        loaded = documents.load_dir(args.folder)
        for d in loaded.documents:
            print(f"ok       {d.path}  ({d.status}, review by {d.review_by})")
        for name, problem in loaded.errors.items():
            print(f"INVALID  {name}: {problem}")
        return 1 if loaded.errors else 0
    if args.cmd == "ingest":
        report = ingest(KnowledgeStore(path), args.folder, embeddings.from_env())
        print(report.summary())
        for name, problem in report.errors.items():
            print(f"  {name}: {problem}")
        return 0 if report.ok else 1
    if args.cmd == "eval":
        svc = _service(":memory:")
        svc.ingest()
        rewriter = QueryRewriter(svc.provider) if args.rewrite and svc.provider else None
        rep = evaluate(svc.retriever, rewriter=rewriter)
        print("\n".join(rep.lines()))
        share = rep.hit3 / rep.answerable if rep.answerable else 0
        return 1 if share < args.min_hit3 or rep.abstain_ok < rep.abstain_total or rep.leaks else 0

    svc = _service(path)
    region = None
    if args.cmd in ("search", "ask"):
        svc.ingest()
        if args.region:
            region = regions.normalize(args.region)
            if region is None:
                print(f"unknown region {args.region!r}")
                return 2
    if args.cmd == "search":
        r = svc.search(args.question, region=region)
        print(f"words: {r.words}  regions named: {sorted(r.regions_named)}  rider region: {region}  timings: {r.timings}")
        for h in r.hits:
            print(f"  PASS {h.chunk_id:34} coverage {h.coverage:.2f} score {h.score:.4f} ranks {h.ranks}")
        for h in r.rejected:
            print(f"  {h.rejected_for:6} {h.chunk_id:32} coverage {h.coverage:.2f} score {h.score:.4f} ranks {h.ranks}")
        return 0
    if args.cmd == "ask":
        a = svc.answer(args.question, region=region)
        print(json.dumps({"status": a.status, "reply": a.reply, "language": a.language, "sources": a.sources,
                          "trace": a.trace_id, "warnings": a.warnings}, ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "stats":
        print(json.dumps(svc.store.stats(), indent=2, default=str))
        return 0
    if args.cmd == "traces":
        for t in reversed(svc.store.recent_traces(args.n)):
            print(f"#{t['id']} {t['at']} {t['status']:11} q={t['question']!r} search={t['search_query']!r}")
            print(f"     cited={t['cited']} timings={t['timings']} warnings={t['warnings']}")
            if t["answer"]:
                print(f"     answer={t['answer']!r}")
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
