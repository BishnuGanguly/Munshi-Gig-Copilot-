# Running and testing Munshi

Everything needed to start the app, exercise every part of it, and know what a pass or a failure means.
Commands are shown for bash and for Windows PowerShell where they differ.

## 1. What you need

| Need | Notes |
|---|---|
| [uv](https://docs.astral.sh/uv/) | Installs Python 3.11+ and every dependency; no `pip`, no system ffmpeg. |
| Docker Desktop (optional) | Only for the one-command start in section 4. |
| A Sarvam API key (optional) | Only for real speech, voice and model. Without it the app still starts. |

PowerShell users: write `curl.exe` (plain `curl` is an alias for something else) and `docker compose`
(two words).

## 2. Setup

```bash
git clone https://github.com/BishnuGanguly/Munshi-Gig-Copilot-.git
cd Munshi-Gig-Copilot-
git checkout claude/init-scaffold       # until it is merged into main
uv sync                                 # creates .venv from the locked versions
```

## 3. Configuration (`.env`)

Nothing is required. To use real services copy the template and edit it:

```bash
cp .env.example .env                    # PowerShell: Copy-Item .env.example .env
```

Minimum for the real thing:

```
BRAIN=sarvam
STT_PROVIDER=sarvam
TTS_PROVIDER=sarvam
SARVAM_API_KEY=your-key
```

One Sarvam key serves speech-to-text, text-to-speech and the language model. The other variables are listed
and explained in `.env.example`. Never commit `.env` (it is git-ignored) and never paste a key into chat or an
issue; if one leaks, revoke it in the Sarvam dashboard and make a new one.

**Token budgets.** Choosing an action may use up to 16,384 tokens and every reply up to 8,192, with 60 seconds per
request (`BRAIN_MAX_TOKENS_CHOOSE`, `BRAIN_MAX_TOKENS_REPLY`, `BRAIN_TIMEOUT`). They are high on purpose and cost
nothing unless used; if Sarvam refuses one as too large, the app halves it and remembers the accepted value.

**Reasoning models.** `sarvam-105b` thinks before answering and the thinking uses up the token budget. The app
asks for `low` reasoning when choosing an action and none when rewording. Override with
`BRAIN_REASONING_SARVAM=low|medium|high|off|omit` if replies come back empty.

## 4. Running the app

### With uv

```bash
uv run uvicorn app.main:app --port 3000
```

Open <http://localhost:3000>. Stop with Ctrl+C. The database is `data/munshi.db`.

### With Docker

```bash
docker compose up --build
```

Open <http://localhost:3000>. No `.env` is needed to start; if one exists next to `docker-compose.yml` it is
read automatically. The database lives in the named volume `munshi-data`, so it survives restarts.

```bash
docker compose logs -f munshi           # follow the logs
docker compose down                     # stop (data kept)
docker compose down -v                  # stop and delete the data volume
docker compose up --build --force-recreate   # after changing .env or code
```

The container runs as a non-root user and has a healthcheck on `/health`
(`docker compose ps` should show `healthy` after a few seconds).

### Keyless mode (what a reviewer sees with no `.env`)

- The page loads and a banner says which services have no key.
- Speech and voice use mocks: the speech mock always "hears" one fixed sentence and the voice mock is a beep.
- The model is **off**, so a typed or spoken message gets: *"The language model key is not set, so I cannot
  understand messages yet. Yes and no still work."*

## 4b. A public live link (Hugging Face Space)

The free Gradio Space runs Munshi's own web page and API unchanged: `deploy/huggingface/space_app.py` starts
the FastAPI app on port 7860, the port Spaces expect.

1. Create the Space on huggingface.co (SDK **Gradio**, free CPU), or let the script create it. An existing
   Space is used as it is; its template `app.py` is replaced. Make a **write** token (Settings, Access
   Tokens) and log in once:
   ```bash
   uv run --with huggingface_hub hf auth login
   ```
2. Put a fresh `SARVAM_API_KEY` and `HF_SPACE=<your-hf-name>/<space-name>` in `.env` (or pass
   `--space`, which also accepts the Space's URL), then check what would be sent:
   ```bash
   uv run --with huggingface_hub python scripts/deploy_space.py --dry-run
   ```
3. Deploy (sets the Space's settings and uploads the app):
   ```bash
   uv run --with huggingface_hub python scripts/deploy_space.py
   ```
4. Wait for the build (a few minutes) on `https://huggingface.co/spaces/<your-hf-name>/munshi`, then share
   the **direct link** the script prints, `https://<your-hf-name>-munshi.hf.space`. Use that one for the
   microphone: browsers may block it inside the framed page on huggingface.co.

What the script sets on the Space: the key as a **secret** (never uploaded as a file), and as variables
`BRAIN`, `STT_PROVIDER`, `TTS_PROVIDER` = `sarvam`, plus the demo settings:

| Variable | Default on the Space | What it does |
|---|---|---|
| `DEMO_MAX_PER_HOUR` | 120 | messages one visitor may send in an hour; then a polite "try later" (HTTP 429) |
| `DEMO_MAX_SAMPLES_PER_HOUR` | 60 | new sample riders ("New rider") one visitor may start in an hour; counted apart from messages |
| `DEMO_MAX_PER_DAY` | 300 | messages all visitors together may send per day; bounds your Sarvam spend |
| `DEMO_NOTICE` | "Public demo: please do not enter real financial details." | a line shown at the top of the page; "Data resets when the app restarts." is added while there is no `DATABASE_URL` |

All three are off when unset, so local runs are unlimited. Change them in the Space's Settings, Variables.

Things to know: the free Space's disk resets when it restarts, so riders' books last only with a
`DATABASE_URL` secret (PostgreSQL; see `docs/design/postgres.md`); a Space that has
been idle sleeps, and the first visit after that takes a minute or two (open it yourself before judging);
re-run step 3 after every change you want live.

## 4c. Sample data for demos

With `DEMO_DATA=new_users`, every **new** rider's book starts with four weeks of realistic entries ending
yesterday: Swiggy and Zomato income (weekends pay most, Mondays least, a day off each week), fuel that rises
in the last week, food, a bike EMI, a recharge, a repair, a Zomato penalty, weekly Swiggy incentives and
savings, and a ₹1,500 daily target. So "aaj ka hisaab" (for yesterday), "kaunsa din sabse accha jaata hai"
and the insight after a save all have something to work with before anything is logged. Today stays
empty, for live logging.

- There are four sample riders — Ravi (Swiggy and Zomato, petrol scooter, Bengaluru), Imran (Blinkit and Zepto,
  electric scooter, Delhi), Suresh (Rapido and Uber bike taxi, Hyderabad) and Lakshmi (Uber and Ola cab, CNG,
  Chennai) — each with their own apps, earnings, costs, EMI and target; the page names the rider.
- The page fills the book on first load and says so, with a **Clear sample data** button; **New rider**
  starts a new book with a new sample. A new rider's first message through the API or the terminal chat
  gets one too.
- Sample rows are tagged (`source = 'demo'` in `transactions` and `targets`), so clearing removes only them.
- The same rider id always gets the same sample, so a demo can be repeated.
- On the Hugging Face Space the deploy script turns it on.

| Setting | Default | What it does |
|---|---|---|
| `DEMO_DATA` | `off` | `new_users` fills each new rider's book |
| `DEMO_DATA_DAYS` | 28 | days of samples (1 to 90) |
| `DEMO_DATA_TARGET` | 1500 | the starting daily target (0 = none) |
| `DEMO_DATA_PROFILE` | none | a JSON file overriding platforms, amounts, weekday pattern, costs ... |

By hand, for any rider and database, whatever `DEMO_DATA` says:
```bash
uv run python scripts/seed_demo.py --show-profile
```
```bash
uv run python scripts/seed_demo.py --user cli --db data/chat.db
```
```bash
uv run python scripts/seed_demo.py --user cli --db data/chat.db --clear
```

## 5. Using the web page

1. Tap the microphone once and say `aaj swiggy se 1400 aaye aur petrol 250 ka dala`. Listening stops by
   itself about a second after you stop talking (tap again to send sooner). The line above the microphone
   says what is happening: Listening, Thinking, Speaking.
2. Munshi reads the entry back out loud and asks "Sahi hai?". With **Hands-free answers** on (the default),
   the microphone opens again by itself when the reply finishes: just say `haan` to save or `nahi` to
   discard, with no tap. Saying nothing for about 6 seconds closes it. The Haan/Nahi buttons still work,
   and tapping while Munshi speaks interrupts it and listens. Typing and uploading are under
   "Type or upload instead"; a typed message never opens the microphone.
3. Ask questions: `aaj kitna kamaya`, `is hafte ka kharcha`, `target 1000 set karo`, `target kitna bacha`.
   For the reports: `aaj ka hisaab` (the daily summary), `swiggy se profit kitna hua` (one app's own profit),
   `is hafte kaunsa app zyada deta hai` (profit per app, per working day).
   Log a platform cost to see it counted against that app: `swiggy ka 50 penalty laga`.
   Patterns, once a few days are logged: `kaunsa din sabse accha jaata hai`, `kis app se kharche ke baad
   zyada bachta hai`, `paisa kahan jaata hai`, `kaunsa hafta sabse kharab tha`. With too little data the
   reply says so ("Not enough entries ... to compare yet").
   Suggestions: `kya karun`, `koi tip do`, `petrol kaise kam karun`, `kis din chhutti lun`. Code finds the
   candidates in the rider's own records (rest day, a rising cost, the target, the app that pays more per
   day, penalties) and the model picks the one that fits the question. They need about a week of entries;
   with sample data on, they work at once. Too little data gets "I don't have a suggestion yet".
   Anything else is answered by the model itself: `phir se bolo` (repeats the last reply; if a "Sahi hai?"
   was waiting, it is asked again and hands-free listens for the answer), `namaste`, `entry kaise delete karun`,
   `petrol ka rate kya hai` (it says it only knows your own records). "हाँ" and "नहीं" in Devanagari, and
   "ஆம்" / "இல்லை" in Tamil, confirm without a model call, like "haan" and "nahi".
4. Every "haan" that saves money is followed by one insight. To hear each kind: set a target
   (`target 1500 rakho`) and log income below it, then above it; log an expense (`petrol 260`) to hear its
   share of the week's earnings. "Better than your usual day" needs income on three earlier days.
   Then log more income: because a cost exists today, the reply says what is left after costs
   ("asli kamai" in Hinglish).
   With a model configured, the model picks which fact to say, so the wording varies; the fixed sentence
   appears only without a model, or when the model's answer used a number that is not a computed fact (a
   warning starting `insight_not_used` is then in the response and the log).
5. Every reply is spoken, typed or not ("Speak replies" under "Type or upload instead" can limit it to voice
   notes). Browsers that cannot play OGG/Opus, such as iPhone Safari, get MP3. If a reply has no voice, the page
   says why under it. The text reply
   appears first and the voice follows ("Preparing the voice reply…"), so you read while it is made; a tap
   then skips it and listens. Each reply shows how long the text and the voice took
   ("replied in 2.1 s · voice 1.2 s").
6. The microphone needs https or localhost, and permission once. On the Hugging Face Space use the direct
   `*.hf.space` link.

Rider identity on the page is a locally stored id. Different ids have separate books.

## 6. HTTP API

| Method and path | Purpose |
|---|---|
| `GET /` | the web page |
| `GET /health` | liveness: `{"status":"ok"}` |
| `GET /status` | which services are configured (booleans and names, never a key) |
| `POST /process` | form fields `user_id`, and `text` or an `audio` file; optional `voice` = `auto` (default), `always`, `never`. Optional, sent by the page so the rider never has to say them: `device_time`, `device_tz`, and with location sharing on `lat`, `lon`, `accuracy_m`, `fix_time` (see `docs/design/location-time.md`). The reply's `place` is `{city, area, shift}` |
| `POST /location` | form fields `user_id`, `lat`, `lon`, optional `accuracy_m`, `fix_time`, `device_time`, `device_tz`: a location ping between messages. Dropped when the rider has not moved since a moment ago; not counted against the demo limits |
| `POST /location/forget` | form field `user_id`: deletes every place stored for that rider |
| `POST /voice` | form fields `user_id`, `message_id` (from `/process`); the voice note of that reply, for that rider only. Cached; not counted against the demo limits. `204` when there is no voice (too long, or the voice service failed) |
| `POST /speak` | form fields `text`, `language` (e.g. `hi-IN`); returns an OGG/Opus voice note |
| `GET /docs` | interactive API explorer |

```bash
curl.exe http://localhost:3000/health
curl.exe http://localhost:3000/status
curl.exe -X POST http://localhost:3000/process -F user_id=rider1 -F "text=aaj swiggy se 1400 aaye"
curl.exe -X POST http://localhost:3000/process -F user_id=rider1 -F "text=haan"
curl.exe -X POST http://localhost:3000/process -F user_id=rider1 -F audio=@note1.ogg
curl.exe -X POST http://localhost:3000/speak -F "text=Aaj ka profit 1150 rupaye hai" -F language=hi-IN -o reply.ogg
```

(On bash use `curl` instead of `curl.exe`.) `/process` returns JSON: `transcript`, `detected_language`,
`normalized_text`, `entries`, `reply_english`, `reply_user_language`, `intent`, `warnings`, and, for a voice
reply, `reply_audio_base64`. A `400` means a bad request (empty input, unreadable or too-long audio); a `502`
means a speech or voice service is down.

## 7. Command-line tools

All run from the repository root with `uv run python scripts/<name>.py`.

| Script | What it does |
|---|---|
| `check_llm.py` | Eleven real model calls: picks the right action, rewords a reply without changing a number, after a save chooses an insight from computed facts without inventing a number, picks `analyze` for "kaunsa din sabse accha jaata hai", explains that analysis using only computed numbers, picks `suggest` for "petrol bahut lag raha hai, kya karun", and from three suggestions chooses the one about fuel; then "फिर से बोलो" goes to `help` and the last question is repeated, and "petrol ka rate kya hai" is answered without an invented price. **Run this first after setting a key.** `--provider sarvam` for one. Exits non-zero on failure. |
| `transcribe_cli.py note1.ogg` | Speech-to-text only; prints the transcript and language. |
| `speak_cli.py "text" --lang hi-IN -o reply` | Text-to-speech; writes `reply.ogg` and `reply.wav`. |
| `converse.py --chat` | Multi-turn terminal chat so confirmations work. `--verbose` shows normalised text; `--fresh` empties the database; `--voice` also writes `data/last_reply.wav`. A path to an audio file sends a voice note. `/quit` leaves. |
| `evaluate.py` | Scores the pipeline on 51 labelled transcripts (section 9). |

Audio formats accepted: ogg, wav, mp3, m4a and anything ffmpeg can read, up to `MAX_AUDIO_SECONDS` (60).
Keep the audio file in the folder you run the command from, or give its path.

## 7b. Testing and debugging from scripts (with the real model)

Three scripts test the whole app without the web page. All use the providers in your `.env`.

**Scripted conversations** (`tests/conversations/core.json`, 11 conversations: logging, no, unclear type,
correction, repeat mid-confirmation, target, summaries and patterns and suggestions on sample data, free
conversation, Devanagari, English). Each turn is checked on what happened (intent, what is awaited, entries
proposed and saved, numbers said), not exact wording. Fresh in-memory database each time.
```bash
uv run python scripts/converse.py
```
```bash
uv run python scripts/converse.py --only repeat --verbose
```
```bash
uv run python scripts/converse.py --repeat 5
```
`--repeat 5` runs each conversation five times and shows how many passed, which measures how consistent the
model is. Add your own conversations to a JSON file in the same format and pass `--file`.

**One message, traced stage by stage**: what the model was sent, its raw answer, finish reason and tokens,
our checks' decisions, the action, and what the rider hears. Several messages run in order.
```bash
uv run python scripts/debug_message.py "aaj Swiggy se 1400 aaye aur petrol 250 ka dala"
```
```bash
uv run python scripts/debug_message.py "aaj Swiggy se 1400 aaye" "phir se bolo" "haan"
```
```bash
uv run python scripts/debug_message.py "kya karun" --sample-data --show-prompts
```
If the model chose no action, the trace says whether it answered in words instead (and shows them) or
ran out of tokens (`finish=length`).

**End to end over HTTP**, against a running server: local, Docker, or the Hugging Face Space. Health,
status, sample data, log, the voice reply, "phir se bolo", "haan", a summary, a suggestion, free
conversation, and optionally a real voice note, each with its time.
```bash
uv run python scripts/e2e_http.py
```
```bash
uv run python scripts/e2e_http.py --url https://<your-hf-name>-<space-name>.hf.space --audio note1.ogg
```

## 8. Automated tests

```bash
uv run pytest -q                        # whole suite, about 4 seconds, no network, no keys
uv run pytest tests/test_brain.py -q    # one file
uv run pytest -k "confirm" -q           # by name
uv run pytest -x -q                     # stop at the first failure
```

The suite (924 tests at the time of writing) is isolated from your `.env`: `tests/conftest.py` forces mock
speech and voice and `BRAIN=none`, so it never calls a real service and never spends money. It covers audio
handling, spoken-amount and script normalisation, every action and confirmation flow, the model guards
(invented numbers, unknown actions, another rider's id), provider configuration and failover, migrations,
the web page, `/status` (no key ever appears) and the Docker files' ports and defaults.

Test a different Python with `uv run --python 3.13 pytest -q`.

**On PostgreSQL.** Point `MUNSHI_TEST_DATABASE_URL` at a throwaway database and the same suite runs on
Postgres (each test gets its own schema, dropped afterwards):
```bash
MUNSHI_TEST_DATABASE_URL=postgresql://munshi:munshi@localhost/munshi_test uv run pytest -q
```
GitHub Actions runs both on every pull request, and before every deploy (`.github/workflows/tests.yml`).

What the tests do **not** prove: that Sarvam's live behaviour matches the mocks (use `check_llm.py`), or that
the Docker image builds (use section 4).

### Browser tests of the voice page (optional)

`tests/browser/` drives the page in Chromium with a fake microphone: one tap completes a whole
log-confirm-save conversation by voice; silence sends nothing; hands-free off waits for a tap; typing never
opens the microphone; it still stops by itself over street noise; no sideways scroll on a phone, light and
dark. It needs Node with Playwright:
```bash
uv run python tests/browser/make_audio.py
```
```bash
uv run python tests/browser/server.py
```
(Add `SLOW_VOICE=1.5` in front of the server command to check that the text reply appears before the voice.)
Then, in a second terminal:
```bash
node tests/browser/hands_free.js
```

## 9. Measuring accuracy (evaluation)

```bash
uv run python scripts/evaluate.py --oracle           # proves the scorer itself; no model call
uv run python scripts/evaluate.py                    # real measurement with the model in BRAIN (costs a little)
uv run python scripts/evaluate.py --lang Hindi       # English, Hinglish, Hindi or Tamil
uv run python scripts/evaluate.py --audio tests/eval/audio   # use <case-id>.ogg clips so speech-to-text is scored too
uv run python scripts/evaluate.py --json report.json
```

It reports amount, type, category and platform accuracy, completeness and intent, split by language and by
clean versus noisy input, plus stage latency and every failure with its likely cause. It exits non-zero when
clean amount accuracy is below `--target` (default 95). `--oracle` answers from the labels, so a perfect
oracle score says nothing about the model; only the run without it does. One known gap: English number
words ("two fifty") are not converted (`en-13`).

## 10. A full manual check, in order

1. `uv run pytest -q` passes.
2. `uv run python scripts/check_llm.py` prints PASS for `sarvam` (needs the key).
3. `uv run python scripts/transcribe_cli.py note1.ogg` prints a sensible transcript (needs a recording).
4. `uv run python scripts/converse.py --chat --verbose`: send `aaj swiggy se 1400 aaye`, then `haan`, then
   `aaj kitna kamaya`. Expect a confirmation, "Saved", then a total of ₹1,400. Then `swiggy ka 50 penalty
   laga`, `haan`, `petrol 250`, `haan`, and `aaj ka hisaab`: expect income ₹1,400, expenses ₹300 (fuel ₹250,
   penalty ₹50), profit ₹1,100.
5. `uv run uvicorn app.main:app --port 3000`, open the page, repeat step 4 by typing and by voice.
6. `docker compose up --build`, open <http://localhost:3000>, confirm `docker compose ps` shows `healthy`.
7. Delete `.env`, run `docker compose up --build` again, and confirm the page loads with the key banner (the
   "no keys needed" requirement).

## 11. Troubleshooting

| Symptom | Cause and fix |
|---|---|
| Banner says the model key is not set | `BRAIN` is `none` or `SARVAM_API_KEY` is empty. Set both in `.env` and restart (in Docker: `docker compose up --force-recreate`). |
| Changed `.env`, nothing changed | Restart the server; Docker needs `--force-recreate`. |
| Every message answers "I could not understand" | Run `check_llm.py`. Look for an auth error (wrong key), an empty reply (raise or lower reasoning, section 3), or a model refusing. Logs show the reason. |
| Reply stays in English for a Hinglish message | Run `check_llm.py`; it fails when the reworded reply equals the English. Make sure you pulled the latest code. |
| `400` on audio | Empty, silent, unreadable or longer than 60 seconds. |
| `502` from `/process` or `/speak` | The speech or voice service rejected the call or is down; the message includes the reason. |
| `curl` behaves oddly on Windows | Use `curl.exe`. |
| `Port 3000 already in use` | Stop the other process, or change the left side of `"3000:3000"` in `docker-compose.yml` (or `--port` for uvicorn). |
| Tests behave differently on your machine | They should not read `.env`; make sure you are on the latest commit and run `uv sync`. |
| Docker build fails at `uv sync --frozen` | `uv.lock` is out of date: run `uv lock`, commit it, rebuild. |

**Logs.** Each pipeline stage logs its latency (`stage=stt latency_ms=...`) and each message logs a summary
line. Set `LOG_LEVEL=DEBUG` for more. In Docker: `docker compose logs -f munshi`.

**Reset the data.** uv: delete `data/munshi.db` (and `data/chat.db` for the chat tool). Docker:
`docker compose down -v`.

**Inspect the data.** `uv run python -c "import sqlite3; c=sqlite3.connect('data/munshi.db'); print(c.execute('select * from transactions').fetchall())"`
(tables: `users`, `transactions`, `targets`, `pending`, `messages`).

## 12. Known limits

- The Docker image has not been built by the author's tooling (no daemon was available); its steps were
  replayed outside Docker. Section 4 is the real test.
- Sarvam pricing is reported inconsistently, and parallel tool calls are not enforced on `sarvam-105b`; the app
  caps them itself.
- The evaluation has never been run against the live model; the numbers are yours to produce.
- WhatsApp is not built; the web page and `POST /process` are the interface.
- Sarvam text-to-speech: the exact language field name is retried both ways, and how `₹1,400` is read aloud
  has not been listened to.
