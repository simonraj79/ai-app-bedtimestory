"""Set-up for the API tests.

These tests drive the real backend through its real routes, the same way a
browser does, but with three things swapped out:

  Google    A stand-in says who is signed in. No Google account, no network.
  Gemini    A stand-in returns a fixed story. No key, no network, no cost.
  Postgres  A real but throwaway database, so the app's own SQL is run for
            real. GitHub starts one for the job; locally you start your own.

They close a gap the other checks leave open: Google accepts sign-in only from
the live address, so sign-in cannot be tried on a Vercel preview. Here the
stand-in lets every signed-in route be tested before a change is merged.

To run them on your own machine, start any local Postgres, create an empty
database whose name contains "test", and point TEST_DATABASE_URL at it:

    createdb ai_apps_test
    TEST_DATABASE_URL=postgresql://postgres:postgres@localhost:5432/ai_apps_test \
        python -m pytest tests/api

Without TEST_DATABASE_URL the tests are skipped locally and fail on GitHub,
where a silent skip would look like a pass.
"""
import os
from pathlib import Path
from urllib.parse import urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[2]

# Made-up values. The client ID only has to match what the stand-in is told to
# expect; the admin address only has to differ from the ordinary test users.
TEST_CLIENT_ID = "stand-in-client-id.apps.googleusercontent.com"
ADMIN_EMAIL = "owner@example.test"

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
TABLES = "sign_ins, stories, interactions, users"


@pytest.fixture(scope="session")
def database_url():
    url = os.environ.get("TEST_DATABASE_URL", "")
    if not url:
        message = "TEST_DATABASE_URL is not set. See tests/api/conftest.py."
        if os.environ.get("CI"):
            pytest.fail(message)
        pytest.skip(message)

    # These tests empty every table before each test. Two guards make sure that
    # can only ever happen to a throwaway database: it must be on this machine,
    # and its name must say it is for tests. A production address fails both.
    parts = urlsplit(url)
    name = parts.path.lstrip("/")
    if parts.hostname not in LOCAL_HOSTS or "test" not in name:
        pytest.fail(
            "Refusing to run: TEST_DATABASE_URL must point at a local database "
            f'whose name contains "test". Got host {parts.hostname!r}, name {name!r}.'
        )
    return url


@pytest.fixture(scope="session")
def backend(database_url):
    """Import the app with test settings, and build its tables from sql/."""
    import psycopg

    # The app reads these once, when it is first imported, so they must be in
    # place before the import below. Values already in the environment win over
    # a developer's .env file, because load_dotenv does not overwrite.
    os.environ.update({
        "DATABASE_URL": database_url,
        "GEMINI_API_KEY": "stand-in-key",
        "GEMINI_MODEL": "stand-in-model",
        "GOOGLE_CLIENT_ID": TEST_CLIENT_ID,
        "ADMIN_EMAIL": ADMIN_EMAIL,
    })

    import api.index
    from app import database

    # If something imported the app earlier with other settings, stop here
    # rather than run against whatever database that was.
    if database.DATABASE_URL != database_url:
        pytest.fail("The app was imported before the test settings were in place.")

    # Start from nothing and apply the same files, in the same order, that
    # built the production tables. A migration that no longer applies cleanly
    # fails here.
    with psycopg.connect(database_url, autocommit=True) as conn:
        conn.execute("DROP SCHEMA public CASCADE")
        conn.execute("CREATE SCHEMA public")
        for path in sorted((ROOT / "sql").glob("*.sql")):
            conn.execute(path.read_text(encoding="utf-8"))

    return api.index.app


class StandInGoogle:
    """Takes the place of Google's check on a sign-in token.

    The real check asks Google whether it signed the token. This one keeps a
    list of the tokens it has handed out and answers from that. Everything
    after the check, which is the app's own code, runs for real.
    """

    def __init__(self):
        self.tokens = {}
        self.unreachable = False
        self.audiences = []  # the client ID the app asked each token to be checked against

    def issue(self, email, name="Test Person", *, sub=None, verified=True, iat=1_800_000_000):
        """Hand out a token, as Google does when someone presses "Sign in"."""
        token = f"stand-in-token-{len(self.tokens) + 1}"
        self.tokens[token] = {
            "sub": sub or f"sub-{email}",
            "email": email,
            "email_verified": verified,
            "name": name,
            "picture": None,
            "iat": iat,
        }
        return token

    def sign_in(self, email, name="Test Person", **claims):
        """The header a signed-in browser sends with every call."""
        return {"Authorization": f"Bearer {self.issue(email, name, **claims)}"}

    def verify(self, token, request, audience):
        from google.auth.exceptions import TransportError

        self.audiences.append(audience)
        if self.unreachable:
            raise TransportError("stand-in: Google cannot be reached")
        if token not in self.tokens:
            raise ValueError("stand-in: not a token Google issued")
        return dict(self.tokens[token])


class StandInGemini:
    """Takes the place of the `httpx` module where the app calls Gemini.

    Only the two calls the app makes are provided: a POST that writes text, and
    the GET that /healthz uses. Anything else would be an AttributeError, which
    is the point - a new outbound call cannot slip through unnoticed.
    """

    def __init__(self):
        import httpx

        self.HTTPError = httpx.HTTPError
        self._connect_error = httpx.ConnectError
        self.reply = (
            "Once upon a time a small dragon lost his slippers.\n\n"
            "He looked under the bed. He looked by the fire. There they were, warm and soft.\n\n"
            "He put them on, curled up, and fell fast asleep."
        )
        self.status = 200
        self.down = False
        self.calls = []

    def Client(self, **kwargs):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def _answer(self, method, url, headers, body):
        self.calls.append({"method": method, "url": url, "headers": headers or {}, "json": body})
        if self.down:
            raise self._connect_error("stand-in: Gemini cannot be reached")
        return _StandInResponse(self)

    def post(self, url, headers=None, json=None):
        return self._answer("POST", url, headers, json)

    def get(self, url, headers=None):
        return self._answer("GET", url, headers, None)


class _StandInResponse:
    def __init__(self, gemini):
        self.status_code = gemini.status
        self._gemini = gemini

    def raise_for_status(self):
        if self.status_code >= 400:
            raise self._gemini.HTTPError(f"stand-in: HTTP {self.status_code}")

    def json(self):
        return {"candidates": [{"content": {"parts": [{"text": self._gemini.reply}]}}]}


@pytest.fixture
def google(backend, monkeypatch):
    from app.services import auth_service

    stand_in = StandInGoogle()
    monkeypatch.setattr(auth_service.id_token, "verify_oauth2_token", stand_in.verify)
    return stand_in


@pytest.fixture
def gemini(backend, monkeypatch):
    from app import main
    from app.services import gemini_service

    stand_in = StandInGemini()
    # Replace the name `httpx` inside these two modules only. The test client
    # below is itself built on httpx and must keep the real one.
    monkeypatch.setattr(gemini_service, "httpx", stand_in)
    monkeypatch.setattr(main, "httpx", stand_in)
    return stand_in


class Database:
    """A direct look at the tables, to check what the app really stored."""

    def __init__(self, url):
        self.url = url

    def rows(self, sql, params=()):
        import psycopg
        from psycopg.rows import dict_row

        with psycopg.connect(self.url) as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(sql, params)
                return cur.fetchall()

    def count(self, table):
        assert table in TABLES.split(", ")
        return self.rows(f"SELECT count(*) AS n FROM {table}")[0]["n"]


@pytest.fixture
def db(backend, database_url):
    import psycopg

    # Every test starts with empty tables and ids that begin again at 1.
    with psycopg.connect(database_url, autocommit=True) as conn:
        conn.execute(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE")
    return Database(database_url)


@pytest.fixture
def client(backend, google, gemini, db):
    """A browser stand-in. Both outside services are always swapped out, so no
    test in this folder can reach the network by accident."""
    from fastapi.testclient import TestClient

    from app import main

    # /healthz remembers its answer for a minute. Forget it between tests.
    main._healthz_cache.update({"at": 0.0, "status": None})
    return TestClient(backend)
