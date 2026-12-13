"""Conversations through the real pipeline, with the providers in your .env: scripted and checked, or typed.

    uv run python scripts/converse.py                         # every conversation in tests/conversations/core.json
    uv run python scripts/converse.py --only repeat           # the conversations whose name contains "repeat"
    uv run python scripts/converse.py --verbose               # also the English reply, the actions and any warnings
    uv run python scripts/converse.py --repeat 5              # run each 5 times: how consistent is the model?
    uv run python scripts/converse.py --file my_tests.json    # your own conversations (same format)
    uv run python scripts/converse.py --json report.json      # also write the results

    uv run python scripts/converse.py --chat                  # type messages yourself (multi-turn, so confirmations
                                                              # work); a path to an audio file sends a voice note
    uv run python scripts/converse.py --chat --verbose        # also show language, normalised text and warnings
    uv run python scripts/converse.py --chat --fresh          # start with an empty book
    uv run python scripts/converse.py --chat --voice          # answer every message with a voice note: data/last_reply.wav

Robustness checks (tests/conversations/robustness.json) also use:
  "vars": {"name": "<SQL>"}                at conversation level: values from the rider's book, used as {name}
                                           in what is said (":user" is the rider)
  "sample_persona": "Suresh"               at conversation level: whose sample book (app/core/demo_data.PERSONAS)
  "location": {"lat": .., "lon": ..}       on a turn: the phone's shared location sent with that message
  "reply_numbers_sql": ["<SQL>", ...]      numbers that must be said, computed from the book right before the turn:
                                           the ground truth a judge would check the answer against. An item can be a
                                           list of SQL: any one of those answers counts (two fair readings)
  "reply_text_sql": ["<SQL>", ...]         the same for a name (an area, a weekday): must appear in the reply
  "forbidden_text": ["km", "re:\\d km"]    words (or "re:" regexes) that would mean a wrong answer
Ground-truth SQL may use km(lat1, lon1, lat2, lon2), area_lat(name) and area_lon(name) (app/core/places.py).
  "forbidden_numbers": [1200, ...]         numbers that would mean a wrong answer
  "no_minus": true                         no money said with a minus sign ("-₹300", "₹-300", "-300")
  "rows_unchanged": true                   the book has exactly the rows it had before the turn
  "reply_script": "Taml"                   most of the reply's letters are in that script (Deva Beng Guru Gujr Orya
                                           Taml Telu Knda Mlym Latn): a Tamil question is not answered in Hindi
  "sources": true                          the reply cites knowledge-base sources
  "source_ids": ["emergency-numbers"]      the articles cited include one of these; [] = no article may be cited
  "reply_contains": ["Aadhaar", ["e-Shram", "ई-श्रम"]]   words the reply must contain (a list: any one of them)
  "saved": [{"amount": 1100, "days_ago": 2}]   in saved/proposed: the day the money was for (a list: any counts)

Each conversation starts with a fresh database (in memory), so they never affect each other or your data.
Checks look at what HAPPENED - the intent, what is awaited, the entries proposed and saved, the numbers said -
not exact wording, which a model varies from run to run. A turn's "say" can be "audio": "path/to/note.ogg".
Exits non-zero if any check fails, so it can gate a deploy.

--chat keeps your book in data/chat.db between runs. Type /quit to leave.
"""
import argparse
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import get_settings  # noqa: E402  (loads .env)
from app import pipeline  # noqa: E402
from app.core import brain, db, demo_data  # noqa: E402
from app.core.dates import now_ist  # noqa: E402

DEFAULT_FILE = ROOT / "tests" / "conversations" / "core.json"


def _as_list(v):
    return v if isinstance(v, list) else [v]


def _num(n) -> str:
    return f"{float(n):g}"


def _matches(entry: dict, want: dict) -> bool:
    for k, v in want.items():
        got = entry.get(k)
        if k == "amount":
            if got is None or abs(float(got) - float(v)) > 0.005:
                return False
        elif k == "days_ago":                   # the day the money was for, counted back from today (IST)
            day = (entry.get("occurred_on") or entry.get("date") or "")[:10]
            if not day or (now_ist().date() - datetime.fromisoformat(day).date()).days not in _as_list(v):
                return False
        elif (got or "").lower() != str(v).lower():
            return False
    return True


def saved_rows(conn, user: str) -> list[dict]:
    """The rider's own entries (sample data excluded)."""
    return [dict(r) for r in conn.execute(
        "SELECT type, amount, category, platform, occurred_on FROM transactions WHERE user_id = ? AND source IS NULL ORDER BY id",
        (user,))]


def scalar(conn, sql: str, user: str):
    """One value from the book (sample data included: it is the rider's book in these checks)."""
    row = conn.execute(sql.replace(":user", "?"), (user,) * sql.count(":user")).fetchone()
    value = row[0] if row else None
    return None if value is None else float(value)


def book_size(conn, user: str) -> int:
    return conn.execute("SELECT count(*) FROM transactions WHERE user_id = ?", (user,)).fetchone()[0]


def _said(result) -> list[str]:
    return [_num(n) for n in brain.numbers_in(brain.normalize_digits(result.reply_user_language or ""))]


def _is_said(n: float, said: list[str]) -> bool:
    return any(abs(float(x) - n) < 0.01 for x in said)


def text_value(conn, sql: str, user: str):
    row = conn.execute(sql.replace(":user", "?"), (user,) * sql.count(":user")).fetchone()
    return None if row is None or row[0] is None else str(row[0])


def _truth(conn, item, user: str, fn) -> list:
    """The acceptable answers for one expectation: one SQL, or a list of SQL of which any answer counts."""
    return [fn(conn, q, user) for q in (item if isinstance(item, list) else [item])]


def _squash(text: str) -> str:
    return "".join(ch for ch in text.lower() if ch.isalnum())


def check_turn(result, expect: dict, conn, user: str, seconds: float, before: dict | None = None
               ) -> list[tuple[str, bool, str]]:
    """[(what, passed, detail)] for one turn. `before`: ground truth and the book's size, taken before the turn."""
    out = []
    before = before or {}
    if "intent" in expect:
        ok = result.intent in _as_list(expect["intent"])
        out.append(("intent", ok, f"{result.intent}" + ("" if ok else f", expected {expect['intent']}")))
    if "awaiting" in expect:
        ok = result.awaiting in _as_list(expect["awaiting"])
        out.append(("awaiting", ok, f"{result.awaiting}" + ("" if ok else f", expected {expect['awaiting']}")))
    if "proposed" in expect:
        missing = [w for w in expect["proposed"] if not any(_matches(e, w) for e in result.entries)]
        out.append(("proposed", not missing, "as expected" if not missing else f"missing {missing}; got "
                    f"{[{k: e.get(k) for k in ('type', 'amount', 'platform', 'category')} for e in result.entries]}"))
    rows = saved_rows(conn, user)
    if "saved" in expect:
        missing = [w for w in expect["saved"] if not any(_matches(r, w) for r in rows)]
        out.append(("saved", not missing, "as expected" if not missing else f"missing {missing}; book has {rows}"))
    if "saved_count" in expect:
        ok = len(rows) == expect["saved_count"]
        out.append(("saved_count", ok, f"{len(rows)}" + ("" if ok else f", expected {expect['saved_count']}")))
    if "reply_numbers" in expect:
        said = [_num(n) for n in brain.numbers_in(brain.normalize_digits(result.reply_user_language or ""))]
        missing = [n for n in expect["reply_numbers"] if _num(n) not in said]
        out.append(("reply_numbers", not missing, "said" if not missing else f"not said: {missing}"))
    if "reply_numbers_sql" in expect:
        said = _said(result)
        truth = before.get("truth", [])           # one list of acceptable answers per expectation
        missing = [opts for opts in truth if not any(n is not None and _is_said(n, said) for n in opts)]
        shown = [[None if n is None else _num(n) for n in opts] for opts in truth]
        out.append(("ground_truth", not missing, f"said {shown}" if not missing else f"truth {shown}, said {said}"))
    if "reply_text_sql" in expect:
        reply = _squash(result.reply_user_language or "")
        truth = before.get("text_truth", [])
        missing = [opts for opts in truth if not any(t and _squash(t) in reply for t in opts)]
        out.append(("ground_truth_text", not missing,
                    f"said {truth}" if not missing else f"truth {truth}, not in the reply"))
    if "forbidden_numbers" in expect:
        said = _said(result)
        wrong = [_num(n) for n in expect["forbidden_numbers"] if _is_said(float(n), said)]
        out.append(("forbidden_numbers", not wrong, "none said" if not wrong else f"said {wrong}"))
    if "forbidden_text" in expect:
        reply = (result.reply_user_language or "").lower()
        bad = [w for w in expect["forbidden_text"]
               if (re.search(w[3:], reply) if w.startswith("re:") else w.lower() in reply)]
        out.append(("forbidden_text", not bad, "none said" if not bad else f"said {bad}"))
    if expect.get("no_minus"):
        minus = [n for n in brain.numbers_in(brain.normalize_digits(result.reply_user_language or ""))
                 if n.startswith("-")]
        out.append(("no_minus", not minus, "none" if not minus else f"said {minus}"))
    if expect.get("rows_unchanged"):
        ok = book_size(conn, user) == before.get("rows")
        out.append(("rows_unchanged", ok, f"{book_size(conn, user)} rows" + ("" if ok else f", was {before.get('rows')}")))
    if "language" in expect:
        ok = result.detected_language in _as_list(expect["language"])
        out.append(("language", ok, f"{result.detected_language}" + ("" if ok else f", expected {expect['language']}")))
    if "reply_script" in expect:
        share = script_share(result.reply_user_language or "", expect["reply_script"])
        out.append(("reply_script", share >= 0.6, f"{share:.0%} of letters in {expect['reply_script']}"))
    if "reply_contains" in expect:     # each item: a word, or a list of words any one of which counts
        reply = _squash(result.reply_user_language or "")
        absent = [w for w in expect["reply_contains"]
                  if not any(_squash(x) in reply for x in _as_list(w))]
        out.append(("reply_contains", not absent, "all said" if not absent else f"not said: {absent}"))
    if expect.get("sources"):
        out.append(("sources", bool(result.sources), f"{len(result.sources)} cited"))
    if "source_ids" in expect:
        cited = [s.get("id") for s in result.sources or []]
        want = expect["source_ids"]
        ok = (not cited) if not want else any(c in want for c in cited)
        out.append(("source_ids", ok, f"cited {cited}"))
    if "max_seconds" in expect:
        ok = seconds <= expect["max_seconds"]
        out.append(("time", ok, f"{seconds:.1f}s" + ("" if ok else f" > {expect['max_seconds']}s")))
    return out


_SCRIPT_RANGES = {"Deva": ("\u0900", "\u097f"), "Beng": ("\u0980", "\u09ff"), "Guru": ("\u0a00", "\u0a7f"),
                  "Gujr": ("\u0a80", "\u0aff"), "Orya": ("\u0b00", "\u0b7f"), "Taml": ("\u0b80", "\u0bff"),
                  "Telu": ("\u0c00", "\u0c7f"), "Knda": ("\u0c80", "\u0cff"), "Mlym": ("\u0d00", "\u0d7f"),
                  "Latn": ("A", "z")}


def script_share(text: str, script: str) -> float:
    """Of the letters in a reply (not digits, ₹ or brand names' Roman letters when the script is Indian), the
    share written in `script`: a Tamil question answered in Hindi or English scores near 0."""
    lo, hi = _SCRIPT_RANGES[script]
    letters = [c for c in text if c.isalpha() or "\u0900" <= c <= "\u0dff"]
    if script != "Latn":          # Roman letters in an Indian-script reply are app names (Swiggy) or e-Shram
        letters = [c for c in letters if not c.isascii()]
    if not letters:
        return 0.0
    return sum(lo <= c <= hi for c in letters) / len(letters)


def _truth_functions(conn) -> None:
    """Distances for ground-truth SQL, computed the way the app computes them."""
    if not hasattr(conn, "create_function"):
        return
    from app.core import data_query, places
    centre = {a: ll for named in places.AREAS.values() for a, ll in named.items()}
    conn.create_function("km", 4, data_query._km)
    conn.create_function("area_lat", 1, lambda a: centre.get(a, (None, None))[0])
    conn.create_function("area_lon", 1, lambda a: centre.get(a, (None, None))[1])


def run_conversation(conv: dict, verbose: bool = False, out=print) -> dict:
    conn = db.connect(":memory:")
    _truth_functions(conn)
    user = "converse"
    db.ensure_user(conn, user)
    if conv.get("sample_data"):
        profile = next((p for p in demo_data.PERSONAS if p.name == conv["sample_persona"]), None) \
            if conv.get("sample_persona") else None
        demo_data.seed(conn, user, now_ist().date(), profile)
    values = {}
    for name, sql in conv.get("vars", {}).items():
        v = scalar(conn, sql, user)
        values[name] = "" if v is None else f"{v:g}"
    turns, failed = [], 0
    for i, turn in enumerate(conv["turns"], 1):
        expect = turn.get("expect", {})
        before = {"truth": [_truth(conn, q, user, scalar) for q in expect.get("reply_numbers_sql", [])],
                  "text_truth": [_truth(conn, q, user, text_value) for q in expect.get("reply_text_sql", [])],
                  "rows": book_size(conn, user)}
        t0 = time.perf_counter()
        try:
            if "audio" in turn:
                path = Path(turn["audio"])
                r = pipeline.process(conn, user, audio=path.read_bytes(), filename=path.name, voice="never")
            else:
                r = pipeline.process(conn, user, text=turn["say"].format(**values), voice="never",
                                     location=turn.get("location"))
        except Exception as exc:                    # a crash is a failed turn, not a dead script
            out(f"  {i}. you> {turn.get('say') or turn.get('audio')}")
            out(f"     CRASH {type(exc).__name__}: {exc}")
            turns.append({"turn": i, "crash": f"{type(exc).__name__}: {exc}"})
            failed += 1
            continue
        seconds = time.perf_counter() - t0
        checks = check_turn(r, expect, conn, user, seconds, before)
        bad = [c for c in checks if not c[1]]
        failed += len(bad)
        out(f"  {i}. you> {r.transcript}")
        out(f"     munshi> {r.reply_user_language}   [{r.detected_language} · {r.intent} · {seconds:.1f}s]")
        if verbose:
            out(f"       english : {r.reply_english}")
            if r.entries:
                out(f"       entries : {[{k: e.get(k) for k in ('type', 'amount', 'category', 'platform', 'status')} for e in r.entries]}")
            if r.warnings:
                out(f"       warnings: {r.warnings}")
        for what, ok, detail in checks:
            if verbose or not ok:
                out(f"       {'ok  ' if ok else 'FAIL'} {what}: {detail}")
        if r.warnings and not verbose:
            out(f"       note warnings: {r.warnings}")
        logged = conn.execute("SELECT actions_json FROM messages WHERE user_id = ? ORDER BY id DESC LIMIT 1",
                              (user,)).fetchone()
        actions = json.loads(logged[0]) if logged and logged[0] else []
        if verbose:
            for a in actions:
                if (a.get("args") or {}).get("sql"):
                    out(f"       sql     : {a['args']['sql']}")
        turns.append({"turn": i, "said": r.transcript, "actions": actions, "reply": r.reply_user_language, "english": r.reply_english,
                      "intent": r.intent, "awaiting": r.awaiting, "seconds": round(seconds, 2),
                      "warnings": r.warnings, "checks": [{"what": c[0], "ok": c[1], "detail": c[2]} for c in checks]})
    return {"name": conv["name"], "failed_checks": failed, "turns": turns}


def chat(verbose: bool = False, fresh: bool = False, voice: bool = False,
         db_path: Path = ROOT / "data" / "chat.db", read=input, out=print) -> int:
    """Talk to Munshi in the terminal, one message at a time."""
    from app.audio import to_pcm_wav
    from app.errors import ServiceUnavailableError
    if fresh and db_path.exists():
        db_path.unlink()
    conn = db.connect(str(db_path))
    mode = "always" if voice else "auto"
    if not brain.enabled():
        out("NOTE: BRAIN is not set, so nothing can be understood. See .env.example.")
    out("Munshi chat. Try: Got 1400 from Swiggy and spent 250 on petrol   (/quit to leave)")
    while True:
        try:
            line = read("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            out("")
            return 0
        if not line:
            continue
        if line == "/quit":
            return 0
        try:
            f = Path(line.strip('"'))
            if f.is_file():
                r = pipeline.process(conn, "cli", audio=f.read_bytes(), filename=f.name, voice=mode)
            else:
                r = pipeline.process(conn, "cli", text=line, voice=mode)
        except (ValueError, ServiceUnavailableError) as exc:
            out(f"munshi> ERROR: {exc}")
            continue
        if verbose:
            out(f"   [{r.detected_language}] heard: {r.transcript!r}\n   normalised: {r.normalized_text!r}"
                f"\n   english: {r.reply_english!r}\n   warnings: {r.warnings}")
        out(f"munshi> {r.reply_user_language}")
        if r.reply_audio:
            wav = ROOT / "data" / "last_reply.wav"
            wav.write_bytes(to_pcm_wav(r.reply_audio))
            out(f"   (voice reply saved: {wav})")


def main(argv=None, out=print) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--file", type=Path, default=DEFAULT_FILE)
    ap.add_argument("--only", help="run only conversations whose name contains this")
    ap.add_argument("--verbose", "-v", action="store_true")
    ap.add_argument("--repeat", type=int, default=1, help="run each conversation this many times")
    ap.add_argument("--json", type=Path, help="write the results here")
    ap.add_argument("--chat", action="store_true", help="type messages yourself instead of running the file")
    ap.add_argument("--fresh", action="store_true", help="with --chat: start with an empty book")
    ap.add_argument("--voice", action="store_true", help="with --chat: answer every message with a voice note")
    args = ap.parse_args(argv)
    get_settings()
    if args.chat:
        import logging
        logging.basicConfig(level="WARNING")
        return chat(args.verbose, args.fresh, args.voice, out=out)
    import os
    if os.getenv("BRAIN", "none").strip().lower() in ("", "none"):
        out("NOTE: BRAIN is not set, so the model is off and most conversations will fail. Set BRAIN=sarvam in .env.")
    convs = json.loads(args.file.read_text(encoding="utf-8"))["conversations"]
    if args.only:
        convs = [c for c in convs if args.only.lower() in c["name"].lower()]
    results = []
    for conv in convs:
        for n in range(args.repeat):
            out(f"\n== {conv['name']}" + (f"  (run {n + 1}/{args.repeat})" if args.repeat > 1 else ""))
            results.append(run_conversation(conv, args.verbose, out))
    out("\n" + "-" * 60)
    by_name: dict[str, list[int]] = {}
    for r in results:
        by_name.setdefault(r["name"], []).append(r["failed_checks"])
    for name, fails in by_name.items():
        passed = sum(1 for f in fails if f == 0)
        mark = "PASS" if passed == len(fails) else "FAIL"
        out(f"{mark}  {name}" + (f"   ({passed}/{len(fails)} runs passed)" if len(fails) > 1 else ""))
    total = sum(1 for r in results if r["failed_checks"] == 0)
    out(f"\n{total}/{len(results)} conversation runs passed")
    if args.json:
        args.json.write_text(json.dumps({"at": datetime.now().isoformat(timespec="seconds"), "results": results},
                                        ensure_ascii=False, indent=1), encoding="utf-8")
        out(f"wrote {args.json}")
    return 0 if total == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
