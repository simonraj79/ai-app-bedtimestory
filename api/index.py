"""Vercel's way in to the backend.

Vercel turns each .py file under api/ into a function and serves it at the
file's path, so this file answers /api. vercel.json sends every /api/... path
here as well. The function is handed the path the browser asked for, /api/story
for one, so the real app is mounted at /api: FastAPI strips that prefix and
app/main.py sees /story, the same route it serves when run locally with uvicorn.

Nothing else lives here. Routes, sign-in and CORS all stay in app/main.py.
"""

import sys
from pathlib import Path

# The project root has to be importable for `app` to resolve. Vercel runs the
# function from the root, but says so nowhere it promises to keep.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import FastAPI

from app.main import app as backend

# Same reasoning as app/main.py: no public route catalogue.
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/api", backend)
