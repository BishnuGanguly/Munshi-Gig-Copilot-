"""Entry point on a Hugging Face Space (Gradio SDK).

The Space installs requirements.txt and runs this file. It serves Munshi's own FastAPI app - the web page and
the API, unchanged - on the port Spaces expect. Settings come from the Space's variables and secrets.

Munshi needs no GPU: speech, the model and the voice all run on Sarvam's servers. On ZeroGPU hardware, though,
the Space is stopped unless the app reports to ZeroGPU when its server starts ("No @spaces.GPU function
detected during startup"). Gradio's own server sends that report; Munshi runs its FastAPI app directly, so it
is wrapped in the `spaces` package's ZeroGPUMiddleware, which sends it on startup, and one @spaces.GPU
placeholder (never called) is declared. Without ZeroGPU both do nothing, and without `spaces` both are skipped.
"""
import os

import uvicorn

# The riders' books: the DATABASE_URL secret (Postgres, permanent) when it is set in the Space's settings;
# otherwise a SQLite file on the Space's disk, which resets when the Space restarts.
os.environ.setdefault("DB_PATH", "data/munshi.db")

try:
    import spaces                                       # present on Hugging Face Spaces
    from spaces.zero import ZeroGPUMiddleware

    @spaces.GPU
    def zero_gpu_placeholder():
        """Never called: only lets the app start on ZeroGPU hardware."""
        return None
except ImportError:                                     # anywhere else
    ZeroGPUMiddleware = None

from app.main import app as munshi  # noqa: E402  (after the environment is set)

# Requests pass straight through; on ZeroGPU it also reports the app as started.
app = ZeroGPUMiddleware(munshi) if ZeroGPUMiddleware else munshi

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "7860")))
