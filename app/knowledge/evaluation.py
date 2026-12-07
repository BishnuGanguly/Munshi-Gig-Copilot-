"""Measuring retrieval against the golden questions in tests/eval/knowledge_cases.json.

Metrics
    hit@1, hit@3   the right article is the first / among the passages given to the model
    MRR            mean of 1/rank of the right article (0 when missing): rewards ranking it higher
    abstain        questions that must find nothing (greetings, money, out of scope) and found nothing
    rewrite cases  questions in a script the articles do not cover, which need the model's search query;
                   reported apart because without a model they are expected to miss
    never          articles a case must not retrieve (another state's law): each one found is a leak

A case may give the rider's `region` (an id from regions.py), searched as the app would for that rider.

Retrieval is measured without a model (deterministic, free, runs in CI). With `rewriter` given, the rewrite
cases are searched with the model's English query, as in production.
"""
import json
from dataclasses import dataclass, field
from pathlib import Path

from .generation import QueryRewriter
from .retrieval import Retriever

CASES = Path(__file__).resolve().parents[2] / "tests" / "eval" / "knowledge_cases.json"


@dataclass
class Report:
    answerable: int = 0
    hit1: int = 0
    hit3: int = 0
    rr: float = 0.0
    abstain_total: int = 0
    abstain_ok: int = 0
    rewrite_total: int = 0
    rewrite_hit3: int = 0
    leaks: int = 0
    by_lang: dict = field(default_factory=dict)
    failures: list = field(default_factory=list)

    def lines(self) -> list[str]:
        n = self.answerable or 1
        out = [f"answerable questions: {self.answerable}",
               f"  hit@1 {self.hit1}/{self.answerable} ({100 * self.hit1 / n:.0f}%)",
               f"  hit@3 {self.hit3}/{self.answerable} ({100 * self.hit3 / n:.0f}%)",
               f"  MRR   {self.rr / n:.2f}",
               f"must find nothing: {self.abstain_ok}/{self.abstain_total}",
               f"articles found that must not be (wrong state): {self.leaks}",
               f"other scripts (need the model's query): hit@3 {self.rewrite_hit3}/{self.rewrite_total}",
               "hit@3 by language: " + ", ".join(f"{k} {v[0]}/{v[1]}" for k, v in sorted(self.by_lang.items()))]
        if self.failures:
            out += ["failures:"] + [f"  - {f}" for f in self.failures]
        return out


def load_cases(path: Path = CASES) -> list[dict]:
    return json.loads(Path(path).read_text(encoding="utf-8"))["cases"]


def evaluate(retriever: Retriever, cases: list[dict] | None = None, k: int = 3,
             rewriter: QueryRewriter | None = None) -> Report:
    rep = Report()
    for c in cases if cases is not None else load_cases():
        query = c["q"]
        if c.get("rewrite") and rewriter is not None:
            rw = rewriter.rewrite(query)
            query = rw.query if rw and rw.query else query
        docs = [h.doc_id for h in retriever.search(query, k, region=c.get("region")).hits]
        for bad in set(c.get("never", [])) & set(docs):
            rep.leaks += 1
            rep.failures.append(f"{c['q']!r} (rider in {c.get('region')}) must not find {bad}")
        if c["doc"] is None:
            rep.abstain_total += 1
            rep.abstain_ok += not docs
            if docs:
                rep.failures.append(f"{c['q']!r} should find nothing, found {docs}")
            continue
        if c.get("rewrite"):
            rep.rewrite_total += 1
            rep.rewrite_hit3 += c["doc"] in docs
            if rewriter is None:
                continue
        rep.answerable += 1
        rank = docs.index(c["doc"]) + 1 if c["doc"] in docs else 0
        rep.hit1 += rank == 1
        rep.hit3 += rank > 0
        rep.rr += 1 / rank if rank else 0.0
        lang = rep.by_lang.setdefault(c["lang"], [0, 0])
        lang[0] += rank > 0
        lang[1] += 1
        if rank != 1:
            rep.failures.append(f"{c['q']!r} want {c['doc']}, got {docs or 'nothing'}")
    return rep
