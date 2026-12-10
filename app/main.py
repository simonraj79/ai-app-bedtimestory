from dotenv import load_dotenv

load_dotenv()  # Must run BEFORE importing modules that read os.environ at load time.

import os
import time

import httpx
import psycopg
from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from app.database import get_conn
from app.schemas import (
    AskRequest, AskResponse, CurrentUser, Interaction, MyStats,
    Story, StoryRequest, StoryResponse, UsageResponse,
)
from app.services.gemini_service import (
    GEMINI_API_KEY, GEMINI_BASE_URL, call_gemini, generate_story,
)
from app.services.admin_service import fetch_usage
from app.services.auth_service import ADMIN_EMAIL, admin_user, current_user
from app.services.chat_service import save_interaction, fetch_recent_history
from app.services.story_service import save_story, fetch_recent_stories, fetch_my_stats

# In production the pages and this API share one address on Vercel, so the
# browser's calls are same-origin and need no CORS allowance at all. The list is
# for local development, where the pages are served from one port and the API
# from another. Unset means "nobody else", which is the right default.
FRONTEND_ORIGINS = [o for o in os.environ.get("FRONTEND_ORIGINS", "").split(",") if o]

# No /docs, /redoc or /openapi.json: this API serves two known frontends, not
# third-party integrators, so a public route catalog is recon surface with no
# reader.
app = FastAPI(title="AI Apps API", docs_url=None, redoc_url=None, openapi_url=None)

app.add_middleware(
    CORSMiddleware,
    allow_origins=FRONTEND_ORIGINS,
    allow_methods=["GET", "POST"],
    # Authorization carries the Google ID token. Leave it out and the browser's
    # preflight is refused before the real request is ever sent - a failure that
    # shows up as "Failed to fetch" with nothing in the backend logs.
    allow_headers=["Content-Type", "Authorization"],
)


# Deliberately says nothing: the app list and route map belong to the two known
# frontends, not to whoever curls the root. A bare 200 still answers "is it up".
@app.get("/")
def root():
    return {"status": "ok"}


# --- App 1: Chat -------------------------------------------------------------

@app.post("/ask", response_model=AskResponse)
def ask(payload: AskRequest, user: CurrentUser = Depends(current_user)):
    question = payload.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Please enter a question.")
    answer = call_gemini(question)
    save_interaction(question, answer, user.id)
    return AskResponse(answer=answer, history=fetch_recent_history(user.id))


@app.get("/history", response_model=list[Interaction])
def history(user: CurrentUser = Depends(current_user)):
    return fetch_recent_history(user.id)


# --- App 2: Bedtime Story ----------------------------------------------------

@app.post("/story", response_model=StoryResponse)
def story(payload: StoryRequest, user: CurrentUser = Depends(current_user)):
    child_name = payload.child_name.strip()
    theme = payload.theme.strip()
    if not child_name:
        raise HTTPException(status_code=400, detail="Please enter the child's name.")
    if not theme:
        raise HTTPException(status_code=400, detail="Please say what the story is about.")
    text = generate_story(child_name, theme, payload.length)
    save_story(child_name, theme, text, user.id)
    return StoryResponse(story=text, history=fetch_recent_stories(user.id))


@app.get("/stories", response_model=list[Story])
def stories(user: CurrentUser = Depends(current_user)):
    return fetch_recent_stories(user.id)


# The reader's own numbers across everything they have made. /stories only ever
# returns the last ten, so a total taken from it would quietly stop counting at
# ten and look like the reader had stalled.
@app.get("/me/stats", response_model=MyStats)
def my_stats(user: CurrentUser = Depends(current_user)):
    # The email comes from the verified token, so this is the same comparison
    # admin_user makes to gate /admin/usage - it just decides whether the page
    # draws a link, rather than whether the data is served.
    return fetch_my_stats(user.id, is_admin=user.email == ADMIN_EMAIL)


# --- Admin -------------------------------------------------------------------

# The dependency is a gate, not an argument - the route needs the check to run
# but has no use for the user it returns.
@app.get(
    "/admin/usage",
    response_model=UsageResponse,
    dependencies=[Depends(admin_user)],
)
def admin_usage():
    return fetch_usage()


# --- Shared ------------------------------------------------------------------

# /healthz must stay unauthenticated - it is what reports auth's own
# dependencies being down - so every hit is an outbound Gemini call anyone can
# trigger in a loop. Caching the answer for 60 seconds closes that: the
# staleness is invisible to a human retrying, and the hub page only calls it
# once per load.
_healthz_cache = {"at": 0.0, "status": None}


@app.get("/healthz")
def healthz():
    if _healthz_cache["status"] is not None and time.monotonic() - _healthz_cache["at"] < 60:
        return _healthz_cache["status"]
    status = {"gemini": False, "postgres": False}
    try:
        with httpx.Client(timeout=10.0) as client:
            client.get(
                f"{GEMINI_BASE_URL}/models",
                headers={"x-goog-api-key": GEMINI_API_KEY},
            ).raise_for_status()
        status["gemini"] = True
    except httpx.HTTPError:
        pass
    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
        status["postgres"] = True
    except psycopg.Error:
        pass
    _healthz_cache["at"] = time.monotonic()
    _healthz_cache["status"] = status
    return status
