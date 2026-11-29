"""Entry point on a Hugging Face Space (Gradio SDK).

The Space installs requirements.txt and runs this file. It serves Munshi's own FastAPI app - the web page and
the API, unchanged - on the port Spaces expect. Settings come from the Space's variables and secrets.
"""
import os

import uvicorn

os.environ.setdefault("DB_PATH", "data/munshi.db")     # the Space's disk; it resets when the Space restarts

from app.main import app  # noqa: E402  (after the environment is set)

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "7860")))
