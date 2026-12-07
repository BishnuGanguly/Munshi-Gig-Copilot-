# Knowledge base content

Each `.md` file here is one article Munshi can answer general questions from. The format is described in
`app/knowledge/documents.py`. The app indexes this folder at start-up; only changed files are re-indexed.

## Rules for content

- **One topic per file**, short sections (`## Heading`), plain sentences. Riders hear the answer spoken.
- **Every fact must come from the source named in the header.** No advice beyond the source.
- **`checked_on`** is when a person last checked the article against its source. **`review_by`** is when it
  must be checked again: after that date it is not served (it is "stale").
- **`regions`** (optional) lists the states an article applies in, by the ids in `app/knowledge/regions.py`
  (`regions: [karnataka]`). Leave it out for anything that applies across India.
- **`questions`** lists how riders ask about it, in Hinglish, Hindi (Devanagari), English and other languages.
  This is what lets a question in Hindi find an English article without any translation.
- Set `status: draft` to keep an article out of answers while it is being written or reviewed; `retired` to
  withdraw it.
- Check a change with `python scripts/kb.py ingest --check` and `python scripts/kb.py eval` before merging.

## Status of the seed content

The first articles (7 Dec 2026) were drafted by an AI assistant from the official sources linked in each
header and cross-checked against news and government summaries. **A person must review each one against its
source before Munshi is used by real riders**, and update `checked_on` when they do.
