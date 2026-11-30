"""Entry point on a Hugging Face Space (Gradio SDK).

The Space installs requirements.txt and runs this file. It serves Munshi's own FastAPI app - the web page and
the API, unchanged - on the port Spaces expect. Settings come from the Space's variables and secrets.

Munshi needs no GPU: speech, the model and the voice all run on Sarvam's servers. "CPU basic" hardware is the
right setting. On ZeroGPU hardware the Space is stopped unless a function is marked @spaces.GPU at startup
("No @spaces.GPU function detected during startup"), so one placeholder is declared below; it is never called
and does nothing on other hardware.
"""
import os

import uvicorn

os.environ.setdefault("DB_PATH", "data/munshi.db")     # the Space's disk; it resets when the Space restarts

try:
    import spaces                                       # present on Hugging Face Spaces

    @spaces.GPU
    def zero_gpu_placeholder():
        """Never called: only lets the app start on ZeroGPU hardware."""
        return None
except ImportError:                                     # anywhere else
    pass

from app.main import app  # noqa: E402  (after the environment is set)

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "7860")))
