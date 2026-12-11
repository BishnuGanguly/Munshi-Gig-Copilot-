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

Each conversation starts with a fresh database (in memory), so they never affect each other or your data.
Checks look at what HAPPENED - the intent, what is awaited, the entries proposed and saved, the numbers said -
not exact wording, which a model varies from run to run. A turn's "say" can be "audio": "path/to/note.ogg".
Exits non-zero if any check fails, so it can gate a deploy.

--chat keeps your book in data/chat.db between runs. Type /quit to leave.
"""
import argparse
import json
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
        elif (got or "").lower() != str(v).lower():
            return False
    return True


def saved_rows(conn, user: str) -> list[dict]:
    """The rider's own entries (sample data excluded)."""
    return [dict(r) for r in conn.execute(
        "SELECT type, amount, category, platform FROM transactions WHERE user_id = ? AND source IS NULL ORDER BY id",
        (user,))]


def check_turn(result, expect: dict, conn, user: str, seconds: float) -> list[tuple[str, bool, str]]:
    """[(what, passed, detail)] for one turn."""
    out = []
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
    if "language" in expect:
        ok = result.detected_language in _as_list(expect["language"])
        out.append(("language", ok, f"{result.detected_language}" + ("" if ok else f", expected {expect['language']}")))
    if "max_seconds" in expect:
        ok = seconds <= expect["max_seconds"]
        out.append(("time", ok, f"{seconds:.1f}s" + ("" if ok else f" > {expect['max_seconds']}s")))
    return out


def run_conversation(conv: dict, verbose: bool = False, out=print) -> dict:
    conn = db.connect(":memory:")
    user = "converse"
    db.ensure_user(conn, user)
    if conv.get("sample_data"):
        demo_data.seed(conn, user, now_ist().date())
    turns, failed = [], 0
    for i, turn in enumerate(conv["turns"], 1):
        t0 = time.perf_counter()
        try:
            if "audio" in turn:
                path = Path(turn["audio"])
                r = pipeline.process(conn, user, audio=path.read_bytes(), filename=path.name, voice="never")
            else:
                r = pipeline.process(conn, user, text=turn["say"], voice="never")
        except Exception as exc:                    # a crash is a failed turn, not a dead script
            out(f"  {i}. you> {turn.get('say') or turn.get('audio')}")
            out(f"     CRASH {type(exc).__name__}: {exc}")
            turns.append({"turn": i, "crash": f"{type(exc).__name__}: {exc}"})
            failed += 1
            continue
        seconds = time.perf_counter() - t0
        checks = check_turn(r, turn.get("expect", {}), conn, user, seconds)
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
        turns.append({"turn": i, "said": r.transcript, "reply": r.reply_user_language, "english": r.reply_english,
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
