"""Vercel entry point: the same FastAPI app that uvicorn runs locally."""

import os
import sys
from pathlib import Path

# Only Vercel runs this file. It sets VERCEL itself only if a project option is on, and the app
# relies on it: without it every visitor would appear to share one address and one rate limit.
os.environ.setdefault("VERCEL", "1")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from server.main import app  # noqa: E402, F401
