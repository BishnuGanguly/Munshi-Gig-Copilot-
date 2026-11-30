"""End to end over HTTP, against a running Munshi: your local server, Docker, or the Hugging Face Space.

    uv run python scripts/e2e_http.py                                    # http://localhost:3000
    uv run python scripts/e2e_http.py --url https://<you>-<space>.hf.space
    uv run python scripts/e2e_http.py --audio note1.ogg                  # also send a real voice note
    uv run python scripts/e2e_http.py --keep                             # keep the test rider's sample data

It plays one rider's session the way the web page does - status, sample data, log, the voice reply, "haan",
a summary, a suggestion, "phir se bolo" - and prints each step with its time and a pass/fail table. The test
rider gets a fresh id each run. On the public Space it uses about 10 of the 20 messages a visitor may send in an
hour.
"""
import argparse
import sys
import time
import uuid

import httpx

STEPS = []


def step(name):
    def wrap(fn):
        STEPS.append((name, fn))
        return fn
    return wrap


class Session:
    def __init__(self, client, user, audio=None):
        self.c, self.user, self.audio, self.state = client, user, audio, {}

    def post(self, path, data, files=None):
        return self.c.post(path, data={"user_id": self.user, **data}, files=files)

    def say(self, text):
        r = self.post("/process", {"text": text, "voice": "never"})
        r.raise_for_status()
        return r.json()


def _reply(j):
    return f"{j.get('reply_user_language')!r}  [{j.get('intent')}, awaiting {j.get('awaiting')}]"


@step("health")
def _health(s):
    r = s.c.get("/health")
    return r.status_code == 200 and r.json().get("status") == "ok", r.text


@step("status")
def _status(s):
    j = s.c.get("/status").json()
    s.state["status"] = j
    parts = {k: j[k]["ready"] for k in ("model", "speech_to_text", "voice")}
    detail = ", ".join(f"{k}={'ready' if v else 'NOT ready'}" for k, v in parts.items())
    detail += f", sample data {'on' if j.get('sample_data') else 'off'}"
    return parts["model"], detail                      # without a model nothing below can work


@step("sample data")
def _sample(s):
    if not s.state["status"].get("sample_data"):
        return None, "off on this server (DEMO_DATA), skipped"
    j = s.post("/demo/start", {}).json()
    return bool(j.get("sample")), f"{j.get('added')} sample entries"


@step("log two entries")
def _log(s):
    j = s.say("aaj Swiggy se 1400 aaye aur petrol 250 ka dala")
    s.state["log"] = j
    ok = j.get("awaiting") == "confirm" and {1400, 250} <= {e.get("amount") for e in j.get("entries", [])}
    return ok, _reply(j)


@step("voice of that reply")
def _voice(s):
    mid = s.state.get("log", {}).get("message_id")
    if not mid:
        return False, "no message id from the previous step"
    t = time.perf_counter()
    r = s.post("/voice", {"message_id": str(mid)})
    took = time.perf_counter() - t
    if r.status_code == 204:
        return False, f"no voice: {r.headers.get('x-voice-warnings')}"
    return r.status_code == 200 and r.content[:4] == b"OggS", f"{len(r.content)} bytes of OGG in {took:.1f}s"


@step("repeat in the middle")
def _repeat(s):
    j = s.say("phir se bolo")
    return j.get("awaiting") == "confirm" and j.get("intent") == "help", _reply(j)


@step("say haan")
def _yes(s):
    j = s.say("haan")
    return j.get("intent") == "confirm" and j.get("awaiting") is None and j["reply_english"].startswith("Saved"), _reply(j)


@step("a summary")
def _summary(s):
    j = s.say("kal ka hisaab" if s.state["status"].get("sample_data") else "aaj ka hisaab")
    return j.get("intent") == "query", _reply(j)


@step("a suggestion")
def _suggest(s):
    j = s.say("kya karun")
    return j.get("intent") == "suggest", _reply(j)


@step("free conversation")
def _chat(s):
    j = s.say("petrol ka rate kya hai aaj")
    return j.get("intent") == "help", _reply(j)


@step("Hindi in Devanagari")
def _hindi(s):
    j = s.say("आज स्विगी से 800 रुपये मिले")
    s.state["hindi"] = j
    return j.get("awaiting") == "confirm" and 800 in {e.get("amount") for e in j.get("entries", [])}, _reply(j)


@step("its voice, as MP3")
def _voice_mp3(s):
    mid = s.state.get("hindi", {}).get("message_id")
    if not mid:
        return False, "no message id from the previous step"
    r = s.post("/voice", {"message_id": str(mid), "format": "mp3"})
    if r.status_code == 204:
        return False, f"no voice: {r.headers.get('x-voice-warnings')}"
    ok = r.status_code == 200 and r.headers.get("content-type", "").startswith("audio/mpeg")
    return ok, f"{len(r.content)} bytes of MP3"


@step("English")
def _english(s):
    j = s.say("Got 1200 from Uber")
    return j.get("awaiting") == "confirm" and 1200 in {e.get("amount") for e in j.get("entries", [])}, _reply(j)


@step("say nahi")
def _no(s):
    j = s.say("nahi")
    return j.get("intent") == "reject" and j.get("awaiting") is None, _reply(j)


@step("a voice note")
def _audio(s):
    if not s.audio:
        return None, "no --audio file given, skipped"
    with open(s.audio, "rb") as f:
        r = s.post("/process", {"voice": "never"}, files={"audio": (s.audio.split("/")[-1].split("\\")[-1], f.read())})
    if r.status_code != 200:
        return False, f"HTTP {r.status_code}: {r.text[:200]}"
    j = r.json()
    return bool(j.get("transcript")), f"heard {j.get('transcript')!r} → {_reply(j)}"


def main(argv=None, client=None, out=print) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default="http://localhost:3000")
    ap.add_argument("--audio", help="a voice note to send as well")
    ap.add_argument("--keep", action="store_true", help="keep the test rider's sample data afterwards")
    args = ap.parse_args(argv)
    client = client or httpx.Client(base_url=args.url.rstrip("/"), timeout=120)
    s = Session(client, f"e2e-{uuid.uuid4().hex[:8]}", args.audio)
    out(f"target: {args.url}   rider: {s.user}")
    results = []
    for name, fn in STEPS:
        t = time.perf_counter()
        try:
            ok, detail = fn(s)
        except Exception as exc:
            ok, detail = False, f"{type(exc).__name__}: {exc}"
        took = time.perf_counter() - t
        mark = "skip" if ok is None else ("PASS" if ok else "FAIL")
        out(f"{mark:4}  {name:22} {took:5.1f}s  {detail}")
        results.append(ok)
        if name == "status" and not ok:
            out("      the model is not ready (BRAIN or SARVAM_API_KEY on the server): stopping here")
            break
    if not args.keep and s.state.get("status", {}).get("sample_data"):
        try:
            s.post("/demo/clear", {})
        except Exception:
            pass
    failed = sum(1 for r in results if r is False)
    out(f"\n{sum(1 for r in results if r)} passed, {failed} failed, {sum(1 for r in results if r is None)} skipped")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
