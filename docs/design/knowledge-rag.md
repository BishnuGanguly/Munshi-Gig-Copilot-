# Knowledge base: retrieval-augmented answers for general questions

Munshi's money answers come from SQLite and code. A rider also asks things no ledger can answer, such as:

- "e-Shram card kaise banaye"
- "garmi mein chakkar aa raha hai"
- "koi OTP maang raha hai"

The knowledge base answers those, and only those. It retrieves passages from reviewed articles, has the model answer from them alone, checks the answer, and cites the source. If any step fails, it says nothing, and Munshi gives its usual help reply.

This document describes the design. It also explains each production-RAG idea as it is used here, so the code can be read as a worked example.

```
                    rider's words
                          |
              brain: intent = help? (money intents never come here)
                          |
   +----------------------v--------------------------------------------+
   | KnowledgeService.answer                                           |
   |                                                                    |
   |  1. retrieve -----> words BM25 + trigram BM25 (+ embeddings)       |
   |                     -> RRF fusion -> freshness filter -> gate      |
   |        no hits? --> 2. rewrite: model makes an English query,      |
   |                        or says "not a general question" -> stop    |
   |  3. generate -----> model answers from numbered passages, JSON     |
   |  4. check --------> JSON, citations, numbers grounded, length      |
   |  5. trace --------> what was searched, found, answered, timings   |
   +----------------------+---------------------------------------------+
                          |
     answered: reply + sources        anything else: normal help reply
```

## Where it sits

- **A separate package and database.** The code is in `app/knowledge/`. The index is `data/knowledge.db`, apart from the riders' `munshi.db`.
  - The index is *derived data*: it is rebuilt from the articles at any time, so it is safe to delete. It holds no rider money data.
- **One entry point.** `brain.handle` calls `answer_from_knowledge` only when the understood intent is `help` and no question is pending.
  - Logging an expense, asking for totals and correcting an entry never touch it.
  - This is the rule that keeps the knowledge base from answering number questions.
- **It fails closed.** Errors, timeouts, "off", and no match all return `None`, and the existing reply runs unchanged. The knowledge base can make Munshi more helpful, but never break it.
- **A feature flag.** `KNOWLEDGE=on|off`. Tests run with it off, except in `tests/test_knowledge.py`.

## 1. Content: the part that matters most

Retrieval can only find what has been written down. Most RAG failures in production are content failures: a stale page, two pages that disagree, or a missing source.

Each article is a Markdown file in `app/knowledge/content/` with a header:

```yaml
---
id: e-shram                         # stable; citations and traces refer to it
title: e-Shram card for gig workers
status: published                   # draft | published | retired. Only published is served
source_name: Ministry of Labour and Employment
source_url: https://eshram.gov.in   # required (https) unless source_name is Munshi
checked_on: 2026-12-07              # when a person last checked it against the source
review_by: 2027-03-07               # after this, it is not served (stale)
tags: [scheme, registration]
questions:                          # how riders actually ask, in their languages
  - e-Shram card kaise banaye
  - ई-श्रम कार्ड कैसे बनाएं
---
## What it is
...
```

Production ideas used here:

- **Validation at ingest (a schema for content).** `documents.parse` refuses an article that has:
  - no source,
  - an `http://` link,
  - a review date before its check date,
  - a duplicate id, or
  - an empty body.

  A broken article is reported and left out; it never crashes the index.
- **Freshness as data.** Scheme rules change, so `review_by` turns "someone should re-check this" into enforcement: a stale article stops being served. `KNOWLEDGE_SERVE_STALE=on` overrides this deliberately.
- **Provenance.** Every answer carries `source_name`, `source_url` and `checked_on`, and the web page shows them under the reply.
- **Questions in the header.** Riders phrase things differently from official pages. Listing real phrasings in Hinglish, Hindi and English is a cheap, very effective retrieval aid, related to "hypothetical question" indexing.

> The 12 seed articles were drafted by AI from official sources. **A person must check each one against its source before real riders rely on it.** See `content/README.md`.

## 2. Ingestion: incremental and idempotent

`ingest.ingest(store, folder, embedder)`, also run as `scripts/kb.py ingest`:

1. It loads and validates every file.
2. For each document, it compares a **content hash** with what is stored:
   - unchanged articles are skipped;
   - changed articles are replaced in one transaction;
   - articles whose file is gone, or has become invalid, are removed.

   Running ingest twice changes nothing; that is what idempotent means.
3. It **chunks** by section (`## ` headings). Long sections are split near 900 characters, with one paragraph of overlap so that a sentence's context is not lost at the cut.
   - Each chunk is indexed with its document title and heading: *contextual chunk headers*. A passage that says "Registration is free" is then still findable as e-Shram.
4. It writes two full-text indexes (below) and, when embeddings are on, embeds only the chunks that have no vector yet.
   - If the embedding service fails, ingest still succeeds with keyword search and reports the error.
5. It records the run in `ingest_runs`, with counts, errors and duration.

There is also a **schema version** in `kb_meta`. When the code's index layout changes, the old derived tables are dropped and rebuilt from the articles on the next start, so no migration is needed.

## 3. Retrieval: hybrid search, fused by rank, then gated

`retrieval.Retriever.search` works in these steps:

1. **Normalise the query.**
   - Use NFKC and convert Indian digits to ASCII.
   - Split by Unicode letter categories, so Devanagari words, with their vowel signs, stay whole.
   - Drop stopwords (English, Hinglish, Hindi), plus greetings and fillers.

   If nothing is left ("namaste", "phir se bolo"), there is nothing to search, and the result is empty. This saves a model call.
2. **Retrievers, each giving a ranked list:**
   - `fts_words`: SQLite FTS5 with BM25 over whole words. Field weights are title 3, question phrasings 2.5, heading 2 and body 1.
   - `fts_grams`: FTS5 *trigram* index with BM25, which tolerates misspellings and spacing ("eshram" vs "e-Shram", "pensn").
   - `dense` (optional, `KNOWLEDGE_EMBEDDINGS=sarvam`): cosine similarity between the query's embedding and every chunk's. It finds passages that share meaning but no words ("bahut paseena aa raha" → heat safety).
     - At this size (tens to hundreds of chunks) a linear scan in Python is faster than running a vector database. Past roughly 50k chunks, move to sqlite-vec or a vector store.
3. **Reciprocal Rank Fusion.** Each chunk scores `sum(1 / (60 + rank))` across the retrievers.
   - BM25 scores and cosines are on different scales and cannot be added.
   - Ranks can be, which is why RRF is the standard way to combine hybrid search.
4. **Filter** out chunks of documents that are unpublished or past `review_by`.
5. **The relevance gate.** Fused scores are relative: the best of bad results still ranks first. To say "I don't know", you need an *absolute* test:
   - at least 50% of the query's content words must appear in the passage (stem and fuzzy match), and *all* of them for a one- or two-word query;
   - or the embedding similarity must be at least 0.55.

   Rejected candidates are kept in the trace, so a missed answer can be diagnosed.
6. **Diversity.** At most 2 chunks per document, and the top 3 overall go to the model.

## 4. Query rewriting, only when needed

If retrieval finds nothing, the model is asked for one small JSON object:

```json
{"general": true, "query": "e-Shram card registration"}
```

- `general: false` (small talk, money questions that slipped through) stops here, and Munshi replies as usual.
- Otherwise the English query is searched once more.

This is how a Tamil question finds an English and Hindi article. It is *adaptive*: the common case (the words match) costs no extra model call.

## 5. Grounded generation

The answer prompt (`generation.SYSTEM_ANSWER`) does four things:

- gives the passages numbered `[1]..[n]`, each with its title, source and date;
- tells the model to answer **only** from them, in the rider's language and style, in two or three short sentences suitable for speech;
- returns JSON: `{"answerable", "language", "answer", "citations"}`;
- treats passages as data, not instructions. This is a guard against *prompt injection* through content.

## 6. Checking the answer: guardrails in code, not in the prompt

`generation.check` rejects the answer if:

- it is not valid JSON, or the model said `answerable: false`;
- it has no citations, or cites a passage that was not given;
- it contains **a number that appears in neither the passages nor the question**. This is the same rule Munshi applies to money replies: models invent fees, ages and phone numbers easily, and a wrong helpline number is dangerous;
- it is longer than 450 characters (it has to be spoken).

A rejected answer is never shown. The rider gets the ordinary help reply, and the trace records why.

## 7. Observability: traces

Every question writes a row in `traces`, pruned to the newest 5000. The row holds:

- the status: `answered`, `no_match`, `not_general`, `unanswered`, `no_model` or `error`;
- the question and the search query, unless `KNOWLEDGE_TRACE_QUESTIONS=off`;
- the hits, with their per-retriever ranks, coverage and similarity, plus the rejected candidates;
- the cited article ids, the answer, any warnings, and the timings for each stage.

The brain's action log stores the trace id, and `/status` reports what is indexed and the last ingest.

This is how a RAG system improves: read the `no_match` and `unanswered` traces, then add an article, a question phrasing or a golden case.

## 8. Evaluation: a regression gate

`tests/eval/knowledge_cases.json` holds golden questions with the article that must be found. It also has cases that must find *nothing*: greetings, money questions, weather, stock tips.

`evaluation.evaluate` reports these metrics:

- **hit@1 and hit@3:** whether the right article is first, or among the passages the model sees;
- **MRR:** rewards ranking the right article higher;
- **abstain:** off-topic questions that correctly found nothing. This matters as much as recall, because a wrong passage gives a confident wrong answer.

The results are broken down by language. Current results (keyword search only, no model):

| metric | result |
|---|---|
| hit@1 | 39/40 |
| hit@3 | 40/40 |
| MRR | 0.98 |
| abstain | 8/8 |

The one Tamil case needs the rewrite step and is reported separately.

`tests/test_knowledge.py` fails the build if hit@3 drops below 95%, hit@1 below 85%, or any abstain case finds something. Every content or retrieval change is therefore measured.

> **Caveat:** many golden questions are close to the articles' own phrasings, so these numbers are optimistic. Grow the set from real `no_match` and `unanswered` traces. Those cases are the honest ones.

What is *not* measured automatically is answer quality: faithfulness and helpfulness. That needs a model or a person to judge. A next step is a small LLM-as-judge run over `scripts/kb.py ask` outputs before each content release.

## 9. Security and privacy

- **Answers come only from reviewed articles in the repository.** There is no web browsing and no user-supplied documents, so there is no injection path from riders into the index.
- **Passages are marked as data in the prompt, and answers are checked in code.** Even a poisoned article cannot make the app show uncited text or invented numbers.
- **Rider data stays separate.** Money data is not in the knowledge database, and the knowledge base never sees the ledger.
- **Trace text is optional.** `KNOWLEDGE_TRACE_QUESTIONS=off` keeps the metrics but not the rider's words.
- **Links are shown safely.** Source links are https only, and the page renders them with `textContent` and `rel=noopener`.

## Operating it

```bash
uv run python scripts/kb.py ingest --check
```

```bash
uv run python scripts/kb.py ingest
```

```bash
uv run python scripts/kb.py search "e-Shram card kaise banaye"
```

```bash
uv run python scripts/kb.py ask "e-Shram card kaise banaye"
```

```bash
uv run python scripts/kb.py eval --min-hit3 0.95
```

```bash
uv run python scripts/kb.py traces -n 20
```

- `ingest --check` validates the articles only. Run it before committing content.
- `ingest` indexes changed articles. The app also does this at startup.
- `search` shows the hits and what the gate rejected, with scores.
- `ask` runs the full answer; it needs `BRAIN=sarvam`.
- `eval` reports the retrieval metrics and exits 1 below the threshold.
- `traces` shows what riders asked and what happened.

**To add or update an article:**

1. Edit the Markdown file and set `checked_on` and `review_by`.
2. Run `ingest --check`.
3. Add a golden case to `knowledge_cases.json`.
4. Run the tests.

Settings are listed in `.env.example` under "Knowledge base".

## Production map: what this is, and what a larger system would add

| Concern | Here | At larger scale |
|---|---|---|
| Content store | Markdown in git, reviewed by pull request | a CMS with review workflow, owners, expiry alerts |
| Index | SQLite FTS5 (words + trigrams), separate file | OpenSearch/Elastic, or Postgres + pgvector |
| Vectors | optional, linear cosine scan | ANN index (HNSW) in a vector DB |
| Fusion | RRF | RRF + a cross-encoder **reranker** |
| Relevance | coverage/similarity gate | reranker score threshold, calibrated on traces |
| Query handling | adaptive rewrite on miss | rewrite + multi-query + intent routing |
| Guardrails | JSON, citations, number grounding, length | the same, plus an NLI/judge faithfulness check |
| Evaluation | golden retrieval set in CI | + answer-quality eval (judge + human), A/B tests |
| Observability | traces table, `/status` | tracing platform, dashboards, alerts on no-match rate |
| Freshness | `review_by` enforced | source monitoring, automatic re-check tickets |

These are the same ideas at a different scale. The design keeps each stage replaceable: a reranker would slot in after fusion, and a vector database would replace `store.embeddings`.
