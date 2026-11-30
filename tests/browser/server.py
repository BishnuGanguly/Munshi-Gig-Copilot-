"""Test server: speech-to-text hears a scripted sequence, the model is scripted, voice replies are mock beeps."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import uvicorn
from app import pipeline
from app.core import brain
from app.core.actions import REGISTRY
from app.main import create_app
from app.stt.base import Transcript
from tests.fakes import FakeProvider

HEARD = []
SCRIPT = ["aaj swiggy se 1400 aaye aur petrol 250 ka dala", "haan", "aaj ka hisaab"]

class SeqStt:
    name = "seq"
    def transcribe(self, wav):
        text = SCRIPT[len(HEARD) % len(SCRIPT)]
        HEARD.append(text)
        return Transcript(text=text, language="hi-IN", confidence=0.9)

pipeline.get_stt = lambda: SeqStt()
def understander():
    n = len(HEARD)
    if n and HEARD[-1] == "phir se bolo":
        return brain.Understander(REGISTRY, FakeProvider([[("help", {})]]))
    calls = [("log_entries", {"entries": [{"type": "income", "amount": 1400, "platform": "Swiggy"},
                                          {"type": "expense", "amount": 250, "category": "fuel"}]})]
    if n and HEARD[-1] == "aaj ka hisaab":
        calls = [("query_summary", {"kind": "summary"})]
    return brain.Understander(REGISTRY, FakeProvider([calls]))
brain.get_understander = understander
import os, time
import app.api.routes as routes
_slow = float(os.getenv("SLOW_VOICE", "0"))         # seconds added to making each voice reply
if _slow:
    _speak = routes.speak_reply
    routes.speak_reply = lambda text, lang: (time.sleep(_slow), _speak(text, lang))[1]
app = create_app(":memory:")
@app.get("/test/reset")
def reset():
    HEARD.clear()
    return {"ok": True}
@app.get("/test/script")
def set_script(steps: str):
    """e.g. /test/script?steps=aaj swiggy se 1400 aaye aur petrol 250 ka dala|phir se bolo|haan"""
    SCRIPT[:] = steps.split("|")
    HEARD.clear()
    return {"script": SCRIPT}
@app.get("/test/heard")
def heard():
    return HEARD
uvicorn.run(app, host="127.0.0.1", port=3060, log_level="warning")
