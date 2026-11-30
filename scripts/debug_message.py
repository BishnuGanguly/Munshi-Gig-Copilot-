"""Trace messages through the pipeline, stage by stage, with the real model: what it was sent, what it answered,
what our checks decided, and what the rider hears.

    uv run python scripts/debug_message.py "aaj Swiggy se 1400 aaye aur petrol 250 ka dala"
    uv run python scripts/debug_message.py "aaj Swiggy se 1400 aaye" "phir se bolo" "haan"     # a sequence
    uv run python scripts/debug_message.py "kya karun" --sample-data                            # with sample data
    uv run python scripts/debug_message.py "petrol ka rate" --show-prompts                       # full prompts too
    uv run python scripts/debug_message.py note1.ogg                                             # a voice note
    uv run python scripts/debug_message.py "aaj ka hisaab" --db data/munshi.db --user web-abc123 # a real book

Each model call shows its prompt (the context part; --show-prompts for all of it), its raw answer, the finish
reason and token use, and its time. Lines from our own checks (a number the rider never said, an answer that
was not usable) are shown where they happened. Uses an in-memory database unless --db is given.
"""
import argparse
import json
import logging
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import get_settings  # noqa: E402  (loads .env)
from app import pipeline  # noqa: E402
from app.core import brain, db, demo_data  # noqa: E402
from app.core.actions import REGISTRY  # noqa: E402
from app.core.dates import now_ist  # noqa: E402
from app.llm import get_provider  # noqa: E402

PROMPTS = {"SYSTEM_UNDERSTAND": "understand (choose an action)", "SYSTEM_RENDER": "reword in the rider's language",
           "SYSTEM_INSIGHT": "insight after a save", "SYSTEM_EXPLAIN": "explain a pattern",
           "SYSTEM_SUGGEST": "choose a suggestion", "SYSTEM_CONVERSE": "free conversation"}


def prompt_name(system: str) -> str:
    for const, label in PROMPTS.items():
        template = getattr(brain, const)
        if system == template or (const == "SYSTEM_UNDERSTAND" and system.startswith(template.split("%")[0])):
            return label
    return "other"


class Recorder:
    """Wraps the real provider and records every call, unchanged."""

    def __init__(self, provider):
        self.p, self.calls = provider, []
        self.name, self.model = provider.name, getattr(provider, "model", "?")

    def _meta(self):
        return {"finish": getattr(self.p, "last_finish", None), "usage": getattr(self.p, "last_usage", {})}

    def choose_actions(self, system, tools, user, max_tokens=None):
        t = time.perf_counter()
        try:
            calls = self.p.choose_actions(system, tools, user, max_tokens)
            self.calls.append({"kind": prompt_name(system), "system": system, "user": user, "ms": _ms(t),
                               "answer": [(c.name, c.args) for c in calls], **self._meta(),
                               "raw": getattr(self.p, "last_response", None)})
            return calls
        except Exception as exc:
            self.calls.append({"kind": prompt_name(system), "system": system, "user": user, "ms": _ms(t),
                               "error": f"{type(exc).__name__}: {exc}", **self._meta()})
            raise

    def complete(self, system, user, max_tokens=None):
        t = time.perf_counter()
        try:
            text = self.p.complete(system, user, max_tokens)
            self.calls.append({"kind": prompt_name(system), "system": system, "user": user, "ms": _ms(t),
                               "answer": text, **self._meta()})
            return text
        except Exception as exc:
            self.calls.append({"kind": prompt_name(system), "system": system, "user": user, "ms": _ms(t),
                               "error": f"{type(exc).__name__}: {exc}", **self._meta()})
            raise


def _ms(t):
    return int((time.perf_counter() - t) * 1000)


class Collect(logging.Handler):
    def __init__(self):
        super().__init__(logging.INFO)
        self.lines = []

    def emit(self, record):
        msg = record.getMessage()
        if record.name.startswith("munshi") and not msg.startswith(("stage=", "brain user=", "user=", "model provider")):
            self.lines.append(f"{record.levelname.lower()}: {msg}")


def _short(text, n=900):
    text = str(text)
    return text if len(text) <= n else text[:n] + f" … ({len(text)} characters)"


def trace(conn, user, message, rec, logs, show_prompts=False, out=print):
    rec.calls.clear() if rec else None
    logs.lines.clear()
    path = Path(message)
    audio = path.read_bytes() if path.suffix.lower() in (".ogg", ".wav", ".mp3", ".m4a", ".webm") and path.exists() else None
    out("=" * 78)
    out(f"rider> {message}" + ("   (voice note)" if audio else ""))
    t = time.perf_counter()
    try:
        r = pipeline.process(conn, user, audio=audio, filename=path.name if audio else None,
                             text=None if audio else message, voice="never")
    except Exception as exc:
        out(f"  CRASH {type(exc).__name__}: {exc}")
        return None
    total = _ms(t)
    if audio:
        out(f"  heard        : {r.transcript}")
    out(f"  normalised   : {r.normalized_text}")
    for i, c in enumerate(rec.calls if rec else [], 1):
        out(f"  model call {i} : {c['kind']}  ({c['ms']} ms, finish={c.get('finish')}, usage={c.get('usage')})")
        context = c["user"].split("The rider says:")[0].strip() if "The rider says:" in c["user"] else c["user"]
        out("    sent       : " + _short(context, 2000 if show_prompts else 600).replace("\n", "\n                 "))
        if show_prompts:
            out("    system     : " + c["system"].replace("\n", "\n                 "))
        if "error" in c:
            out(f"    ERROR      : {c['error']}")
        else:
            out(f"    answered   : {_short(c['answer'])}")
            if c["kind"].startswith("understand") and not c["answer"]:
                raw = c.get("raw") or {}
                msg = ((raw.get("choices") or [{}])[0].get("message") or {}) if isinstance(raw, dict) else {}
                out(f"    no action  : the model answered with text instead: {_short(msg.get('content'), 400)!r}"
                    if msg.get("content") else "    no action  : empty answer (see finish above)")
    if logs.lines:
        out("  our checks   :")
        for line in logs.lines:
            out(f"    {line}")
    out(f"  action       : {r.intent}" + (f"   awaiting {r.awaiting}" if r.awaiting else ""))
    if r.entries:
        out(f"  entries      : {[{k: e.get(k) for k in ('type', 'amount', 'category', 'platform', 'status')} for e in r.entries]}")
    out(f"  english      : {r.reply_english}")
    out(f"  rider hears  : {r.reply_user_language}   [{r.detected_language}]")
    if r.warnings:
        out(f"  warnings     : {r.warnings}")
    out(f"  total        : {total} ms")
    return r


def main(argv=None, out=print) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("messages", nargs="+", help="text, or a path to a voice note; several run in order")
    ap.add_argument("--db", help="a database file (default: a fresh in-memory one)")
    ap.add_argument("--user", default="debug")
    ap.add_argument("--sample-data", action="store_true", help="start the book with sample entries")
    ap.add_argument("--show-prompts", action="store_true", help="print the full prompts too")
    args = ap.parse_args(argv)
    get_settings()
    provider = get_provider()
    out(f"model: {provider.name + ' / ' + getattr(provider, 'model', '?') if provider else 'none (BRAIN is not set)'}")
    rec = Recorder(provider) if provider else None
    logs = Collect()
    root = logging.getLogger("munshi")
    saved = (brain.get_understander, brain.get_renderer, root.level, root.propagate)
    try:                                        # put everything back afterwards (it may run inside another program)
        if rec:
            brain.get_understander = lambda: brain.Understander(REGISTRY, rec)
            brain.get_renderer = lambda: brain.Renderer(rec)
        root.addHandler(logs)
        root.setLevel(logging.INFO)
        root.propagate = False
        conn = db.connect(args.db or ":memory:")
        db.ensure_user(conn, args.user)
        if args.sample_data:
            n = demo_data.seed(conn, args.user, now_ist().date())
            out(f"sample data: {n} entries added" if n else "sample data: already there")
        for m in args.messages:
            trace(conn, args.user, m, rec, logs, args.show_prompts, out)
    finally:
        brain.get_understander, brain.get_renderer, level, root.propagate = saved
        root.setLevel(level)
        root.removeHandler(logs)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
