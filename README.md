# Munshi Gig Copilot

**A voice money assistant for Indian gig riders.** Know your real income, earn more from every hour, and get
help when something goes wrong. By voice, in the rider's own language.

**Try it:** [bishnuganguly-munshi-gig-copilot.hf.space](https://bishnuganguly-munshi-gig-copilot.hf.space)
(public demo, limited messages per visitor and per day).

A rider says *"aaj Swiggy se 1400 aaye aur petrol 250 ka dala"*. Munshi reads it back, saves it after
*"haan"*, and tells them what they actually kept today. They never pick a language or fill in a form.

## What a rider can do

| | |
|---|---|
| **Sign up by voice** | Name, city and apps, asked out loud. Our code reads each answer and asks again rather than guess. Nothing is stored until the last step. |
| **Log money** | Income, expenses and savings, several in one sentence, up to 90 days back. Every entry is read back and saved only after "haan". |
| **Fix mistakes** | "250 nahi 300 tha", "undo", or a change to an older entry: shown as before/after and applied only after "haan". |
| **Ask about their money** | "aaj ka hisaab", "is hafte kitna bacha", "15 tareekh ko kitna kamaya", "sabse bada kharcha". |
| **Get insights** | Which day, app, area or shift pays best; where the money goes; a daily target and streak. Every number is computed by our code. |
| **Decide where to go** | "Whitefield jaana worth hai?": road distance from their live location (Geoapify) plus what they have earned there before. |
| **Get help** | Government schemes, insurance, fraud, heat, accidents, police complaints: answered from reviewed articles with sources. Emergencies always lead with "call 112 / 108". |
| **Hear the answer** | A voice note in gets a voice reply in the same language. |

Languages: Hindi, Hinglish, English, Bengali, Tamil, Telugu, Kannada, Marathi and the other languages Sarvam
supports, detected per message.

## How it works

```
voice note ─► Hear        Sarvam speech-to-text (also reports the language)       app/stt/
           ─► Understand  Sarvam language model picks 1 of 12 actions             app/core/brain.py
           ─► Compute     our code + the database do all the maths                 app/core/actions.py, tools.py
           ─► Check       our guardrails accept or reject what the model wrote     app/core/brain.py, validate.py
           ─► Speak       Sarvam language model words it; Sarvam voice speaks it   app/tts/
```

The model chooses and words; it never computes a figure and never writes to the database.

**Actions** (`app/core/actions.py`, declared once in a registry that is also the model's tool list):
`log_entries`, `correct_entry`, `delete_entry`, `change_data`, `query_summary`, `analyze`, `suggest`,
`set_target`, `get_target_progress`, `how_far`, `ask_data`, `help`.

- **`ask_data`**: for questions no fixed action covers, the model writes one read-only SELECT. It runs on a
  throwaway copy of that rider's rows only (`app/core/data_query.py`).
- **`change_data`**: for edits beyond the last entry, the model's UPDATE/DELETE is dry-run on a copy. Our code
  shows the diff, then applies it itself after "haan" (`app/core/data_change.py`).
- **General questions** go to the knowledge base (`app/knowledge/`): keyword search over reviewed articles,
  answers must cite them, and "I don't know" beats a guess.

### Guardrails

The AI is never allowed to:

- **Invent a number.** Any amount the rider never said is refused, in actions and in replies.
- **Do the maths.** Every rupee comes from our code and the database.
- **Save without a yes.** Every entry, change or deletion is read back and waits for "haan".
- **Write to the database.** It never touches live data; our code makes every write.
- **Fill in the blanks.** If income or expense is unclear, it asks.
- **Reply in the wrong script.** A Tamil question gets a Tamil answer, or one retry, then a safe reply.

And around the data:

- **Never left hanging.** If the model fails or is slow, a fixed reply arrives in time.
- **One rider, one book.** The rider's id never comes from the model; every query is filtered by rider.
- **Odd answers re-asked.** A query that looks wrong gets one guided retry.
- **Sources, or silence.** Knowledge answers use only matching passages and add no new numbers.
- **Emergency first.** "Call 112 or 108" always leads, even if the model's answer fails.
- **Location stays private.** Opt-in, rounded to about 110 m, deleted after 120 days; "forget" deletes it all.

## Data

**PostgreSQL** in production (`DATABASE_URL`), SQLite locally (`DB_PATH`). Same schema, versioned migrations.

| Table | Holds |
|---|---|
| `users` | the rider's profile from sign-up, last language |
| `transactions` | type, amount, category, platform, date, area, shift, source |
| `pending` | the one action waiting for "haan" (expires after 30 minutes) |
| `targets` | daily income targets, with history |
| `presence` | rounded location pings, for area and shift insights |
| `messages` | every turn, its intent and the actions it caused (the audit trail) |

The knowledge index is a separate SQLite file, rebuilt from `app/knowledge/content/`.

## Running it

No keys are needed to start: the page opens and says which services are not configured.

```bash
docker compose up --build        # then open http://localhost:3000
```

Or with Python 3.11+ and [uv](https://docs.astral.sh/uv/):

```bash
uv sync
uv run uvicorn app.main:app --port 3000
```

For the real thing, copy `.env.example` to `.env` and set:

```
BRAIN=sarvam
STT_PROVIDER=sarvam
TTS_PROVIDER=sarvam
SARVAM_API_KEY=...        # one key for speech, model and voice
GEOAPIFY_API_KEY=...      # optional: "how far / worth going" questions
DATABASE_URL=...          # optional: PostgreSQL instead of SQLite
```

Then check the model once with `uv run python scripts/check_llm.py`. Keep keys in `.env` (ignored by git) or
in the host's secrets, never in code. Every other setting is explained in `.env.example`.

## Testing

```bash
uv run pytest -q
```

- **Every push and pull request:** the suite runs on SQLite and on a real PostgreSQL 16
  (`.github/workflows/tests.yml`). No keys needed; model, speech and voice are faked.
- **Live, with the real model** (by hand from the Actions tab; needs repository secrets):
  `live-eval.yml` (conversations checked against SQL ground truth), `emergency-eval.yml`,
  `change-probe.yml`, `check-maps.yml`.
- **Knowledge sources:** `kb-sources.yml` checks each article against its live source page, monthly.
- `scripts/evaluate.py` scores logging on labelled transcripts in several languages.

## Deploying

A push to `main` (including a merged pull request) runs the tests, then publishes the Hugging Face Space
(`.github/workflows/deploy-space.yml`). Keys live in the Space's secrets. Steps and demo settings are in
[docs/RUNNING_AND_TESTING.md](docs/RUNNING_AND_TESTING.md).

## HTTP API

| Route | |
|---|---|
| `GET /` | the app page |
| `POST /process` | one message: `user_id` plus `text` or `audio` |
| `POST /voice`, `POST /speak` | the voice for a reply / for any text |
| `POST /register` | voice sign-up |
| `POST /location`, `POST /location/forget` | share or delete location |
| `GET /today`, `GET /rider` | the day's totals, the rider's profile |
| `GET /status`, `GET /health` | what is configured (never a key), liveness |

The full reference is at `/docs` while the app runs.

## Layout

```
app/
  api/routes.py      HTTP routes
  web/index.html     the page: tap to talk, read and hear the reply
  pipeline.py        one message end to end, with per-stage timings
  stt/ tts/ llm/     Sarvam speech, voice and model adapters (+ mocks)
  text/              spoken amounts to digits, platform names, script checks
  core/              actions, guardrails, database, insights, suggestions,
                     registration, location (presence, places, maps, travel)
  knowledge/         articles, ingest, retrieval and grounded answers
scripts/             converse, check_llm, check_maps, evaluate, kb, deploy_space, ...
docs/                running and testing, design notes, demo script
tests/               unit tests, conversations and labelled cases
```

## Design notes

- [Knowledge base (RAG)](docs/design/knowledge-rag.md)
- [Location and time](docs/design/location-time.md)
- ["How far / worth going"](docs/design/how-far.md)
- [PostgreSQL](docs/design/postgres.md) and [two-tier data](docs/design/two-tier-data.md)
- [Demo script](docs/demo/DEMO_SCRIPT.md)

## Not built yet

- A WhatsApp channel (it would sit on top of `POST /process`).
- An end-of-day summary sent without being asked.
- Real rider recordings for evaluation: today's labelled cases are transcripts.
