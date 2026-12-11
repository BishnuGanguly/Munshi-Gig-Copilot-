# Feasibility: RAG (retrieval) for Munshi's backend

Branch: `claude/rag-feasibility`. Status: study and an offline probe; nothing in `app/` changed.

## 1. Verdict

**Classic RAG should not be the core of Munshi.** Munshi's answers are numbers about one rider's own money and,
soon, sessions. Those must come from SQL that our code runs, never from text a model reads and paraphrases. The
current design already follows the pattern that the text-to-SQL literature recommends for accuracy: the model
only *chooses* a named action (a "semantic layer" of fixed metrics), our code computes, and number guards block
any figure the rider did not say or the code did not produce.

**Retrieval is worth adding in four narrow places**, all inside SQLite, in this order:

| # | Where | What it fixes | Needs | Value | Effort |
|---|---|---|---|---|---|
| 1 | **Name matching** (areas, rider's own place names, platforms, categories) | Misheard names: "kormangala", "vitfield", "zomaato" | FTS5 (built in) + alias tables | High | Small |
| 2 | **Knowledge answers** for `help` questions (how Munshi works, e-Shram, welfare boards, platform FAQs, safety) | Today Munshi says "I can't know that" | FTS5 over a small, vetted, dated knowledge base | Medium | Medium (content) |
| 3 | **Retrieved examples for the router** (few-shot), grown from confirmed messages | Hindi/Tamil/Hinglish phrasing the prompt doesn't cover | Multilingual embeddings + vector search | Medium | Medium |
| 4 | **Memory of the rider's own words** ("what did I say about the EMI?", street notes) | Questions about past conversation | FTS5 over `messages`, per rider | Low–medium | Small |

**Not recommended:** text-to-SQL (the model writing SQL over the rider's money), stuffing database rows into
prompts, or a separate vector database server.

## 2. Why not text-to-SQL or row-stuffing

- Text-to-SQL produces queries that run and return plausible but wrong numbers, and the same question can give
  different numbers on different runs. Benchmarks show accuracy rises to near 100% only when the model is
  restricted to a defined set of metrics, which is what Munshi's registry already is.
- Putting rows into the prompt lets the model add, round or mis-copy figures, which the number guards exist to
  prevent. Money questions should keep going: model picks action → code computes → model rewords.
- New questions are handled by adding a metric or query kind to the registry (with tests), not by letting the
  model improvise SQL.

## 3. Evidence: offline probe (`research/rag/retrieval_probe.py`, since removed; it is in the git history)

Runs with no model, no network and no new dependency, on SQLite FTS5 with the trigram tokenizer.

**Name matching:** 14 of 15 misheard Bengaluru area names matched the right area ("kormangala", "koramangla",
"kora ke paas", "endiranagar", "vitfield", "white feild", "belandur", "ilectronic siti"...). The one miss, "ech
es aar" for HSR, is spelled-out letters: it needs an alias entry, which the table supports. **Feasible now.**

**Example retrieval for routing:** the 36 example phrases in the registry were indexed and each of the 59
labelled cases in `tests/eval/cases.json` retrieved its closest example.

| | Result |
|---|---|
| Closest example has the right intent | 33/59 (56%) |
| Right intent among the closest 3 | 46/59 (78%) |
| By language (closest example) | Hinglish 13/18 · English 9/15 · Hindi 7/16 · Tamil 4/10 |

Every complete miss in Devanagari or Tamil returned **nothing**: the examples are in Roman script, so letter
pieces never overlap. Lexical search cannot bridge scripts. Retrieved examples therefore need **multilingual
embeddings** (meaning, not letters), plus examples in every script. Lexical retrieval is good enough for names,
not for intent.

## 4. The four uses in detail

### 4.1 Name matching (do first; feeds the sessions work)
- Tables: `areas`, `area_aliases` (shared), `rider_places` (the rider's own words → area); an FTS5 trigram index
  over aliases.
- Flow: the area words from the router → exact alias → FTS5 best match above a score margin → else "Woh kaunsa
  area hai?". A confirmed answer is saved as the rider's alias, so the next time it matches exactly.
- Same mechanism for platforms ("swigi", "zomaato", "blinket") and categories.

### 4.2 Knowledge answers for `help`
- Content: 30–80 short, vetted passages, each with a source link and a "checked on" date: using Munshi; e-Shram
  registration; Karnataka and Rajasthan welfare boards; insurance schemes; heat and rain safety; what platforms
  say about payouts. Written in English plus Hindi and Hinglish.
- Flow: when the router calls `help`, retrieve the top 2–3 passages and give them to the conversation prompt as
  facts. The existing rule "every number must appear in the context" still applies, and the reply names the
  source ("e-Shram site ke hisaab se…").
- Risk: wrong or stale guidance. Mitigation: vetted content only, dates shown, review every 3 months, and the
  current refusal for loans, investment and tax advice stays.

### 4.3 Retrieved examples for the router
- An example bank: registry examples, the eval phrases, and **confirmed real messages**. When a rider says
  "haan" to a read-back, the message and the action it led to become a verified example (no personal amounts:
  digits replaced by a placeholder). The bank improves itself without anyone labelling data.
- At routing time, add the 3–5 most similar examples to the prompt.
- Embeddings, options:
  - **Sarvam `embeddinggemma-2`** (OpenAI-style `/v2/embeddings`): same vendor and key, but offered on
    provisioned throughput enabled per organisation, and Indian-language quality is not documented.
  - **`potion-multilingual-128M`** (Model2Vec static embeddings, 101 languages, distilled from bge-m3): runs on
    CPU in milliseconds with no GPU; quality about 90% of LaBSE on MTEB. Adds the `model2vec` package and a
    model download at build time.
- Vector search: at a few thousand examples, a plain dot product in Python is fast enough; `sqlite-vec` is
  pre-1.0 with uncertain maintenance, so it is not needed yet.
- **Gate:** adopt only if the live evaluation (`scripts/evaluate.py` with the real model) improves intent and
  entry accuracy, especially for Hindi and Tamil, with no drop elsewhere and acceptable latency.

### 4.4 Memory of the rider's own words
- FTS5 index over the `messages` table, always filtered by `user_id`.
- New action: "maine EMI ke baare mein kya bola tha?" → the rider's own past messages, newest first.
- Deleted with the rider's data.

## 5. Other robustness fixes found during the review (not RAG)

| Finding | Fix | Effort |
|---|---|---|
| Foreign keys are declared but not enforced (SQLite leaves them off by default) | `PRAGMA foreign_keys=ON` on every connection, with a test | Tiny |
| `messages` has no index on `user_id`; recent turns are read on every message | `CREATE INDEX … ON messages (user_id, id)` | Tiny |
| The Space's database is wiped on every restart | Hugging Face persistent storage, or a nightly backup (`sqlite3 .backup`) to a private dataset repo | Small–medium |
| The router has no fallback when the model is down except "key not set" or "didn't understand" | Use high-confidence lexical retrieval (Hinglish/English only) to handle the most common intents and always confirm | Small |
| The evaluation set has 59 cases, few non-log intents | Grow it to ~200 with the sessions and knowledge questions, and run it in CI with the oracle | Medium |

## 6. Plan

1. **Name matching** with FTS5 and alias tables, plus the two tiny database fixes. (Fits the sessions work.)
2. **Knowledge base** for `help`: write and vet the passages, FTS5 retrieval, source-naming replies, tests.
3. **Example bank** from confirmed messages; try embeddings behind a setting; keep only if the live evaluation
   improves.
4. **Rider memory** search.

Each step: tests, the evaluation harness before and after, and no change to how money is computed.
