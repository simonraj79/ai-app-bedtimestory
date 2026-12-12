# AI Apps

Two **single-turn** AI apps behind a hub page — static pages and a FastAPI
backend, both on Vercel, Gemini for the model, Postgres on Neon for the record.

| # | App | Page | What it does |
|---|---|---|---|
| 1 | 💬 Chat | `chat.html` | Ask a question, get a short answer. Every exchange is saved. |
| 2 | 🌙 Bedtime Story | `story.html` | A gentle ~200-word story built around a child's name and a theme. |
| 📖 | Your story stats | `mystats.html` | Your own totals — words, read-aloud time, reading level, who each story was for. |
| 📊 | Usage | `admin.html` | Owner-only: who signed in, how often, and what they made. Not linked from the hub. |

**Single-turn** means one request in, one answer out. The model never sees
earlier exchanges — the saved history is for *you* to read back, not context fed
into the prompt.

**Sign in with Google to use either app.** Your stories and questions are scoped
to you — no other *user* can read them, which is what `WHERE user_id = %s`
guarantees. The owner can, via `/admin/usage`; say so plainly rather than
promising "only you", which no app with an admin view can honestly offer. Pages
still load signed out — the button is just disabled until you sign in.

Sign-in appears on the two app pages only, not on the hub. The hub carries a
short *How it works* instead.

## 🚀 Live

| | |
|---|---|
| **App** | <https://ai-app-bedtimestory.vercel.app> |
| **API** | <https://ai-app-bedtimestory.vercel.app/api/> |
| Health | <https://ai-app-bedtimestory.vercel.app/api/healthz> |
| Your story stats | <https://ai-app-bedtimestory.vercel.app/mystats.html> |
| Usage (owner only) | <https://ai-app-bedtimestory.vercel.app/admin.html> |

A merge to `master` deploys both halves in one Vercel build: the pages and the
backend function. See [How a change ships](#how-a-change-ships).

The first request after a quiet spell is slower, because the function has to
start and the Neon database has to wake. Allow a few seconds. The pages
themselves load instantly from the CDN.

Until December 2026 the backend ran on Render. It moved because Render's free
Postgres expires 30 days after it is created; Neon's free plan does not expire.

## Architecture

```
                        ┌──► Google: sign in, get an ID token (JWT)
                        │
Browser ──(static files)┴─► Vercel CDN:  frontend/
   │
   └──(fetch /api/..., same origin, Authorization: Bearer <jwt>)──► Vercel Function:  FastAPI
                                  ├──httpx───────► Gemini API
                                  ├──google-auth─► Google certs (verify the JWT)
                                  └──psycopg────► Neon Postgres (one DB, four tables)
```

In production the pages and the backend are **one deployment on one origin**.
Vercel serves `frontend/` from its CDN and runs the backend as a function under
`/api`. `api/index.py` is the function's way in: it mounts the app from
`app/main.py` at `/api`, so `/api/story` in production is the same route as
`/story` when the backend runs locally. `frontend/config.js` derives the backend
address from the hostname, so there is nothing to edit when moving between local
and production.

Locally the pages and the backend still run on two ports, which are two origins.
That is the only place CORS matters now, and it is why `FRONTEND_ORIGINS` exists.

Sign-in uses a **Google ID token rather than a session cookie**. That choice was
forced when the backend lived on another domain, where no cookie could span the
two. It is kept because it is still the simplest thing that works: there is no
client secret, no redirect URI and no callback route; the browser is handed a
signed token and the backend checks the signature.

```
api/index.py               Vercel's way in - mounts app/main.py at /api, nothing else
app/                       backend - API only, no HTML
  main.py                  CORS + routes + /healthz
  database.py              DATABASE_URL + get_conn()
  schemas.py               chat models, story models, CurrentUser, usage models
  services/
    gemini_service.py      the only file that talks to Gemini
    auth_service.py        the only file that talks to Google identity
    text_stats.py          stdlib only - counts, Flesch scores, genre lexicon
    chat_service.py        save_interaction / fetch_recent_history
    story_service.py       save_story / fetch_recent_stories / fetch_my_stats
    admin_service.py       fetch_usage - totals, per-person counts, 14-day series, genres, recent feed
frontend/                  frontend - static, deploys to Vercel
  index.html               hub - no sign-in, three cards + How it works
  chat.html  story.html    the two apps - sign-in lives here
  mystats.html             the reader's own totals and charts
  admin.html               owner-only usage, not linked from the hub
  config.js                BACKEND_URL + escapeHtml + sign-in + readingBand/readingTime
  style.css                every colour, font and layout rule, for all five pages
  favicon.svg
  fonts/                   Sora and Literata, served from here, with their licences
sql/001_create_interactions.sql
sql/002_create_stories.sql
sql/003_create_users.sql       one row per Google account, keyed on google_sub
sql/004_add_user_id.sql        nullable user_id on both tables + indexes
sql/005_create_sign_ins.sql    one row per actual sign-in, deduped on token_iat
sql/006_add_story_stats.sql    nullable word/sentence/level/genre columns on stories
scripts/smoke_gemini.py    exercises both apps without touching the database
tests/test_text_stats.py   unit tests for text_stats.py - no key, no database, no network
tests/api/                 API tests: sign-in and every route, with stand-ins for Google and Gemini
.github/workflows/ci.yml   the four checks that run on every pull request
requirements-dev.txt       Ruff + pytest, for the checks only - Vercel never installs it
ruff.toml  pytest.ini  .htmlvalidate.json   settings for the checks
vercel.json  .vercelignore Vercel deploy - pages, function, /api rewrite, security headers
.python-version            3.13
```

## Tech stack

Audited and upgraded 8 August 2026. All versions verified working together.

| Layer | Choice | Version | Why |
|---|---|---|---|
| Language | Python | **3.13** | Pinned via `.python-version`, which Vercel reads. Its default is 3.12; we pin so the runtime matches what's tested. |
| Web framework | FastAPI | `0.141.*` | Typed validation at the boundary. API only — it serves no HTML. |
| ASGI server | Uvicorn `[standard]` | `0.52.*` | `[standard]` adds `watchfiles` for `--reload`. |
| HTTP client | HTTPX | `0.28.*` | Calls the Gemini REST API. |
| Database driver | psycopg `[binary]` | `3.3.*` | `[binary]` ships wheels — no local C toolchain. |
| Config | python-dotenv | `1.2.*` | Loads `.env` in development. On Render the env vars are real. |
| Sign-in | google-auth `[requests]` | `2.56.*` | Verifies the Google ID token on every authenticated request. **The `[requests]` extra is required, not optional** — `google.auth.transport.requests` imports `requests`, and without it the backend fails at *import*. That is why this backend has two HTTP clients: httpx is ours, `requests` is google-auth's transport. |
| Database | PostgreSQL | **16** locally, **18** on Neon | Docker locally; Neon's free plan in production, reached through its connection pooler. |
| Model | Gemini | `gemini-3.5-flash-lite` | ~500 requests/day on the free tier (vs 20/min for `3.6-flash`), no hidden thinking tokens. Set via `GEMINI_MODEL`. |
| Frontend | Plain HTML + CSS + vanilla JS | — | No build step, no framework, no bundler. |
| Backend host | Vercel | Hobby (free) | One function, `api/index.py`. Uvicorn is not used there; it stays in `requirements.txt` for local runs. |
| Frontend host | Vercel | Hobby (free) | Static, from `frontend/`. Same project and same address as the backend. |
| Database host | Neon | free plan | Connected through Vercel's Neon integration, which sets `DATABASE_URL`. |
| Checks | Ruff, pytest, html-validate | `0.17.*`, `9.2.*`, `11.28.0` | Run by GitHub Actions on every pull request. See [How a change ships](#how-a-change-ships). |

**No ORM, no migration tool, no logging framework, no frontend framework, and no
Jinja2** — the frontend is static and deploys separately. The one test tool is
pytest, and it is a development dependency only: it lives in
`requirements-dev.txt`, which Vercel never installs.

Pins are **minor-locked with a floating patch** (`0.141.*`): security fixes arrive
automatically, surprise API changes don't.

## Run it locally

You need **two** servers: one for the pages and one for the backend. Production
puts both on one address; locally they are two origins, so CORS applies here and
`FRONTEND_ORIGINS` must be set.

**1. Postgres** (needs Docker Desktop running):

```bash
docker start ai-apps-pg
```

First time only:

```bash
docker run -d --name ai-apps-pg -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=ai_apps -p 5432:5432 postgres:16
docker exec -i ai-apps-pg psql -U postgres -d ai_apps < sql/001_create_interactions.sql
docker exec -i ai-apps-pg psql -U postgres -d ai_apps < sql/002_create_stories.sql
docker exec -i ai-apps-pg psql -U postgres -d ai_apps < sql/003_create_users.sql
docker exec -i ai-apps-pg psql -U postgres -d ai_apps < sql/004_add_user_id.sql
docker exec -i ai-apps-pg psql -U postgres -d ai_apps < sql/005_create_sign_ins.sql
docker exec -i ai-apps-pg psql -U postgres -d ai_apps < sql/006_add_story_stats.sql
```

In order — `004` and `005` both add foreign keys to `users`, so `003` has to
exist first, and `006` alters `stories`.

**2. Backend** — terminal one:

```powershell
.\venv\Scripts\Activate.ps1
uvicorn app.main:app --reload
```

**3. Frontend** — terminal two:

```powershell
python -m http.server 5500 --directory frontend --bind 127.0.0.1
```

Open <http://localhost:5500>.

> Port **5500**, not 3000 — Docker Desktop holds 3000 on this machine.
> `FRONTEND_ORIGINS` in `.env` must match exactly, scheme and port included.

## Check it's healthy

```bash
curl http://localhost:8000/healthz     # {"gemini":true,"postgres":true}
python -m scripts.smoke_gemini         # Gemini only, no database

# and the routes that must never answer without a token
curl -i http://localhost:8000/stories  # 401
curl -i http://localhost:8000/history  # 401
```

Expect ~2.5s for a chat answer, ~6–8s for a story.

## See your saved conversations

```bash
docker exec ai-apps-pg psql -U postgres -d ai_apps \
  -c "SELECT id, question, created_at FROM interactions ORDER BY id DESC;"

docker exec ai-apps-pg psql -U postgres -d ai_apps \
  -c "SELECT id, child_name, theme, created_at FROM stories ORDER BY id DESC;"
```

Each row is a **complete, self-contained exchange** — question, answer, model,
timestamp, and since sign-in a `user_id`. Nothing links one row to the *next*.
That's the single-turn design: a log of exchanges, not a conversation transcript.

Rows written before sign-in existed have `user_id IS NULL` and always will —
they show up as *"(before sign-in)"* on the usage page rather than being dropped.

Data survives `docker stop`/`start`; lost only on `docker rm`.

## Analytics

Two views. Both need a signed-in caller; each shows only what that caller is
entitled to see.

**Your story stats** — `mystats.html`. Reached from a card on the hub and from a
chip in the story page's auth bar. Anyone signed in gets their own numbers, and
only their own — every query filters on the `user_id` from the verified token
and takes no parameter that could widen it.

| | |
|---|---|
| Tiles | stories · words · words each |
| Story length | column chart, one per story, oldest first — with a collapsed table twin so no value needs a hover |
| Reading level | meter, the average against an easier→harder scale |
| Who they were for | horizontal bars per child |
| What they were about | horizontal bars per genre |

Charts are hand-written inline SVG — no chart library, no build step. One mark
colour throughout, because genre and child names are nominal: colouring each bar
separately would re-encode what bar length already shows. The colours live in
`style.css` with every other colour on the site, and the contrast was measured,
not eyeballed: the lamp-coloured mark reads **10.86:1** against the panel it
sits on (marks need 3:1), axis text 6.16:1 (text needs 4.5:1), and gridlines
sit at 1.37:1 — recessive by design.

**Usage** — `admin.html`, restricted to `ADMIN_EMAIL`. Not linked from the hub.
The owner reaches it from a link on their own stats page, shown only when the
server sets `is_admin` on `/me/stats` — the browser never decides this for itself,
because it can decode a token but not verify one. Anyone else who finds the URL
gets `403`.

| | |
|---|---|
| Tiles | people · sign-ins · stories · questions |
| Last 14 days | per day: distinct people, sign-ins, stories, questions |
| People | per person: sign-ins, stories, questions, joined, last seen |
| Story genres | per genre: stories, average words, reading level |
| Recent activity | the last 20 actions across both apps |

Sign-ins are counted from the `sign_ins` table rather than `users.last_seen_at`,
which is overwritten on every request and so cannot answer "how many times".
Rows are deduped on the ID token's `iat` claim — fixed for a token's life and
different only when Google issues a new one — so a token reused across fifty
requests counts once.

Straight from the database, if you want the shape rather than the summary:

```sql
-- Who has signed in, how often, when they were last about.
SELECT u.email, count(g.id) AS sign_ins,
       to_char(max(u.last_seen_at), 'YYYY-MM-DD HH24:MI') AS last_seen
FROM users u LEFT JOIN sign_ins g ON g.user_id = u.id
GROUP BY u.id, u.email ORDER BY sign_ins DESC;

-- Sign-ins per day, quiet days included. generate_series, not GROUP BY: a day
-- with no rows cannot be grouped, so grouping alone silently drops it and the
-- chart draws a misleadingly continuous line.
SELECT d.day, count(g.id) AS sign_ins
FROM (SELECT generate_series(current_date - interval '29 days', current_date, interval '1 day')::date AS day) d
LEFT JOIN sign_ins g ON g.created_at::date = d.day
GROUP BY d.day ORDER BY d.day;

-- Came back, or signed in once and never returned?
SELECT count(*) FILTER (WHERE n = 1) AS one_and_done,
       count(*) FILTER (WHERE n > 1) AS returned
FROM (SELECT user_id, count(*) AS n FROM sign_ins GROUP BY user_id) s;
```

## API

| Method | Route | Auth | Purpose |
|---|---|---|---|
| `GET` | `/` | — | JSON banner — confirms the API is up |
| `POST` | `/ask` | 🔐 | `{question}` → `{answer, history[]}` |
| `GET` | `/history` | 🔐 | Your 10 most recent exchanges |
| `POST` | `/story` | 🔐 | `{child_name, theme, length?}` → `{story, history[]}`. `length` is `short` \| `medium` \| `long`, defaulting to `medium`. |
| `GET` | `/stories` | 🔐 | Your 10 most recent stories |
| `GET` | `/me/stats` | 🔐 | Your own totals across every story you have made — words, read-aloud time, reading level, who each was for, what they were about |
| `GET` | `/admin/usage` | 🔐 owner | Totals, per-person counts, a 14-day daily series, and the 20 most recent actions |
| `GET` | `/healthz` | — | `{"gemini": bool, "postgres": bool}` — always 200; a diagnostic, not a gate |

🔐 means `Authorization: Bearer <google-id-token>`. History is **per user** — the
`user_id` comes from the verified token, never from the request body.

Errors: `400` blank input or unknown length · `401` missing, expired or invalid
token · `403` signed in but not `ADMIN_EMAIL` · `422` malformed body (Pydantic) ·
`429` free-tier quota exceeded · `502` Gemini, Postgres, **or Google's certs
endpoint** unreachable.

`401` and `502` are kept apart deliberately: *"your sign-in has expired"* is
useless advice to someone holding a valid token whose verification simply could
not reach Google.

The `401` is raised **before** the model is called, so unauthenticated traffic
costs no Gemini quota.

### Built for a tired parent in a dark room

Choices in `story.html` that look cosmetic but are not: one-tap **suggestion
chips** (a blank "what should it be about?" is the worst thing to face at 8pm);
the child's name **remembered** between nights; a **Short / Just right / Longer**
control; an animated **writing** state that explains the cold start after 12s;
the story set at **1.15rem / 1.8 line-height** with a persisted **A− / A+**
toggle for reading aloud; **auto-scroll** to the story; and **collapsed history**,
because ten full stories inline is ~1,800 words of scrolling on a phone.

### Laid out for the screen it is on

One stylesheet, `frontend/style.css`, serves all five pages. It has no build
step and no framework. The page changes shape at two widths.

| Screen | What the story page does |
|---|---|
| Phone, under 640px | One column. The suggestions sit in three rows that slide sideways, so **Tell me a story** is on the first screen. The story runs the full width of the screen. |
| Tablet, from 640px | One wider column. The suggestions wrap, and the story sits on a framed sheet. |
| Laptop and desktop, from 992px | Two columns: the form on the left, the story on the right. On a tall screen the form stays in place while the story scrolls. |

![The story page before and after the redesign, on a desktop](docs/redesign/story-desktop.png)

The look is a night sky: deep navy, one warm "reading lamp" colour for the next
thing to do, and one cool colour for links and focus rings. It is dark on
purpose and has no light theme, because the story page is read in a dim room.
The colours and the display font match the
[portfolio site](https://simonraj79.github.io) this app is shown on.

Two fonts are served from `frontend/fonts/`: **Sora** for headings and
**Literata** for the story text. They are not loaded from Google, because the
security header in `vercel.json` lets this site load fonts from itself only.
Both are under the SIL Open Font License, and each licence file sits beside its
font.

Every text colour was measured against the surface behind it. The lowest is
small print on a panel, at 6.16:1 (text needs 4.5:1). The edge of each text box
and button reads 3.22:1 against its panel (controls need 3:1).

More before-and-after pictures are in [`docs/redesign/`](docs/redesign/).

## Configuration

`.env` — backend runtime config, never committed:

| Variable | Value |
|---|---|
| `GEMINI_API_KEY` | From <https://aistudio.google.com/apikey> |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` |
| `DATABASE_URL` | `postgresql://postgres:postgres@localhost:5432/ai_apps` |
| `FRONTEND_ORIGINS` | Comma-separated origins allowed to call the API. **Local only.** Leave it unset on Vercel, where the pages and the API share an origin. |
| `GOOGLE_CLIENT_ID` | The OAuth 2.0 **Web application** client ID — see below |
| `ADMIN_EMAIL` | The one Google address allowed to read `/admin/usage` |

Read with `os.environ["..."]` at import time, so a missing one is a loud
`KeyError` at startup rather than a confusing failure later. `FRONTEND_ORIGINS`
is the one exception: unset means no other origin may call the API.

On Vercel these live under **Settings → Environment Variables**, set for both
Production and Preview. `DATABASE_URL` is not typed in by hand: the Neon
integration sets it, along with a dozen `PG*` and `POSTGRES_*` names the app
does not read. `GOOGLE_CLIENT_ID` and `ADMIN_EMAIL` are not secrets the way
`GEMINI_API_KEY` is: the client ID is **public by design** (it ships in
`frontend/config.js` too), and `ADMIN_EMAIL` is a personal address kept out of
git, not a credential. Knowing it grants nothing — you still need a Google token
proving you own it.

### Creating the OAuth client

There is **no API and no gcloud command** that lists or creates a consumer OAuth
client. It is console-only, so this is by hand, once:

1. <https://console.cloud.google.com/apis/credentials> — pick the project, and
   **check which Google account the browser is signed in as.** Creating the
   client under one account and then signing into the app with another is the
   easy mistake here: everything works except `/admin/usage`, which 403s.
2. **OAuth consent screen** → scopes `openid`, `email`, `profile` → **Publish**.
   Leaving it in *Testing* caps the app at 100 hand-added test users. At these
   scopes publishing needs no Google review and shows no "unverified app"
   warning, so there is no reason to stay in Testing.
3. **Create credentials → OAuth client ID → Web application.**
4. **Authorized JavaScript origins** — *not* redirect URIs. This flow never
   redirects and has no redirect URI at all:
   - `http://localhost:5500`
   - `https://your-project.vercel.app`

   No trailing slash, no path, or you get `origin_mismatch` at runtime.
   Changes take about **5 minutes to propagate** — a brand-new client that fails
   straight away is usually just not live yet.
5. Copy the client ID into **three** places: `.env`, Vercel's environment variables, and
   `GOOGLE_CLIENT_ID` in `frontend/config.js`. A stale value there rejects every
   sign-in silently, because it is what the token's `aud` claim is checked
   against.

A fresh checkout ships a placeholder
(`REPLACE_WITH_CLIENT_ID.apps.googleusercontent.com`) in `frontend/config.js`;
this repo's copy holds the real ID. Either way, check the **deployed** file
rather than the one you edited — a wrong client ID fails at Google's end, so
nothing appears in the backend log at all:

```bash
curl -s https://ai-app-bedtimestory.vercel.app/config.js | grep GOOGLE_CLIENT_ID
```

### One sign-in affordance

`config.js` does **not** call `google.accounts.id.prompt()`, and has no
`auto_select`. One Tap is a prompt rather than a sign-in, so dismissing it left
people signed out and it reappeared on the next page — and it depends on FedCM,
third-party cookies and no content blocker, so it worked on some machines and
silently did nothing on others. The rendered button is the only way in.

With an active Google session that button renders **personalised**, showing the
account name inside its iframe. It looks like a "sign in as…" card but is one
control, not a leftover overlay.

`frontend/config.js` — `BACKEND_URL` is auto-detected from the hostname, so
there is nothing to edit per environment. It also holds `GOOGLE_CLIENT_ID` and
the sign-in client. **Never put a key in `frontend/`** — every visitor can read
it. The client ID is not a key: this flow has no client secret, which is why it
suits a static frontend.

`.render.env` and `.vercel.env` — **tooling only**. They hold account-wide
control-plane keys, are gitignored, and must never be deployed. Both tokens were
rotated on 8 Aug 2026, so anything exposed earlier is dead. The Render one has
had no use at all since the backend left Render, and can be revoked.

Nothing in the repo reads them any more: Vercel deploys from Git, and
`deploy_frontend.py` — the only consumer `VERCEL_TOKEN` ever had — was deleted
once the Vercel link went live. Keep the files only if you use the APIs by hand;
otherwise revoking both leaves nothing to leak.

## How a change ships

No change goes straight to the live site. Each one takes the same six steps.

| Step | What happens | Who or what does it |
|---|---|---|
| 1. Issue | The change is written down as a GitHub issue: what is wrong, and what "done" looks like. | A person, or Claude when asked |
| 2. Branch | The work is done on a branch of its own, never on `master`. | Claude, or a person |
| 3. Pull request | The branch is offered for merging. The pull request names the issue it closes. | Claude, or a person |
| 4. Checks (CI) | Four checks run by themselves. Vercel also builds a preview copy of the site and posts its link on the pull request. | GitHub Actions and Vercel |
| 5. Merge | A person reads the change, opens the preview, and presses Merge. Merging is blocked until the checks pass. | A person |
| 6. Deploy (CD) | Vercel publishes `frontend/` and the backend function in one build. The branch is deleted. | Vercel and GitHub |

**CI** stands for continuous integration: every proposed change is tested
before it joins `master`. **CD** stands for continuous deployment: once a
change is on `master`, it is published without anyone doing it by hand.

### Why each step is there

- **Issue.** Writing the problem down first settles what "done" means before
  any code is written. It also leaves a record of why the change was made.
- **Branch.** The live site is built from `master`. Work on a branch cannot
  break it.
- **Pull request.** It puts the whole change in one place to be read, with the
  check results and the preview link beside it.
- **Checks.** A machine tests every change in the same way every time. People
  forget steps when they are busy; the checks do not.
- **Merge by a person.** The checks show that a change is sound. They cannot
  show that it is wanted. Claude may write a change, but only a person merges
  it.
- **Automatic deploy.** Publishing by hand is where steps get missed. Here the
  same build runs each time, within a minute of the merge.
- **Branch deleted.** A merged branch has no further use, and old branches hide
  the ones still in progress.

### The four checks

They are set out in [`.github/workflows/ci.yml`](.github/workflows/ci.yml).

| Check | Tool | What it catches |
|---|---|---|
| Lint | [Ruff](https://docs.astral.sh/ruff/) | Mistakes that can be seen by reading the Python without running it: a name that was never defined, an import nobody uses, a syntax error. |
| Unit tests | [pytest](https://docs.pytest.org/) | Wrong answers. Each test gives `text_stats.py` a small input whose right answer can be worked out by hand, such as a six-word story, and fails if the code disagrees. |
| HTML check | [html-validate](https://html-validate.org/) | Invalid markup in `frontend/`, such as a label that points at nothing. |
| API tests | [pytest](https://docs.pytest.org/), with a throwaway Postgres | Faults in sign-in and in the routes behind it: a route left open to anyone, one person able to read another's stories, the usage page open to someone who is not the owner, a file in `sql/` that no longer applies. |

The API tests call the real backend through its real routes, as a browser
does, with three things swapped out. A stand-in takes Google's place and says
who is signed in. A stand-in takes Gemini's place and returns a fixed story.
The database is a real Postgres that GitHub starts for the job and throws away
with it, built from the files in `sql/`, so the app's own SQL is run for real.
The stand-ins are in [`tests/api/conftest.py`](tests/api/conftest.py).

The checks run on a GitHub-hosted runner. That is a temporary Linux machine
which GitHub starts for the job and throws away when it ends. No AI model is
involved in running them. This repository is public, so the runner is free.
No check needs a key or a paid service, and none can reach the live site or
the live database.

To run the same checks on your own machine before opening a pull request:

```bash
pip install -r requirements-dev.txt
ruff check .
python -m pytest --ignore=tests/api
npx --yes html-validate@11.28.0 "frontend/*.html"
```

The API tests also need the app's own packages and an empty local database
whose name contains "test". They empty every table before each test, so they
refuse to run against anything else. With the Docker container from
[Run it locally](#run-it-locally):

```bash
pip install -r requirements.txt -r requirements-dev.txt
docker exec ai-apps-pg createdb -U postgres ai_apps_test
TEST_DATABASE_URL=postgresql://postgres:postgres@localhost:5432/ai_apps_test python -m pytest tests/api
```

### What the checks do not cover

They never call the real Gemini or the real Google, and they never touch the
live database. Those need real keys, and a check that needs a paid key is a
check that gets switched off. So the checks cannot show that the Gemini key is
valid, that Google's own sign-in button works in a browser, or that the
settings on Vercel are right. `/api/healthz` on the preview, the
[after-release test](#after-a-release) and `scripts/smoke_gemini.py` cover
that ground.

### What a preview link is for

A Vercel preview is for looking at the pages. **Sign-in does not work on it**,
and that is expected. Google answers "Error 400: origin_mismatch", because the
OAuth client lists only the live address as an authorised JavaScript origin, and
each preview sits at a temporary address of its own.

A preview does run its own copy of the backend, so `/api/healthz` on a preview
address shows whether the function starts and can reach Gemini and Postgres.
Previews share the production database; with sign-in refused, nothing on a
preview can write to it.

So on a preview, check layout, wording and `/api/healthz`. Check sign-in, chat
and stories on the live site once the change is merged.

### After a release

The checks sign in through a stand-in, not through Google itself, so each
release ends with a short test by hand on the live site. It takes about a
minute.

1. Open <https://ai-app-bedtimestory.vercel.app/api/healthz>. Both values
   should be `true`.
2. Open the Bedtime Story page and sign in with Google.
3. Ask for one short story. It should appear, and then be listed under
   "Earlier stories", which is read back from the database.

If any step fails, put the last good version back first and find the cause
second. In Vercel, open **Deployments**, find the previous Production
deployment, and choose **Instant Rollback** from its menu. No new build is
needed. A rollback restores the code only. It does not undo a change to an
environment variable or to the database.

Then fix the fault through a new issue and pull request, like any other change.

### What the pipeline has caught so far

| Run | Issue and pull request | What it showed |
|---|---|---|
| 1, 10 Dec 2026 | [#1](https://github.com/simonraj79/ai-app-bedtimestory/issues/1), [#2](https://github.com/simonraj79/ai-app-bedtimestory/pull/2) | Added the three checks. On its first run the HTML check found three real faults in pages that had looked fine: two buttons with no `type`, and a label that pointed at an element a label cannot name. They were fixed in the same pull request. |
| 3, 11 Dec 2026 | [#7](https://github.com/simonraj79/ai-app-bedtimestory/issues/7), [#8](https://github.com/simonraj79/ai-app-bedtimestory/pull/8) | Added the API tests, 43 of them. They found no fault in the app. Their worth is in what they now guard: each was shown to fail when the rule it guards was removed on a scratch copy, such as the owner-only gate or the filter that keeps one person's stories from another. |
| 2, 10 Dec 2026 | [#3](https://github.com/simonraj79/ai-app-bedtimestory/issues/3), [#4](https://github.com/simonraj79/ai-app-bedtimestory/pull/4) | Moved the backend from Render to Vercel and the database to Neon. The preview build showed two faults before anything went live: the function stopped at a missing setting, and it ran in Washington while the database is in Singapore. Both were put right before the merge. |

### The gap that was closed, and the one that remains

Google accepts sign-in only from the live address, so sign-in cannot be tried
on a preview copy. Until 11 December 2026 that meant a fault in sign-in, or in
any route behind it, would first be seen on the live site.

The API tests closed most of that gap
([#7](https://github.com/simonraj79/ai-app-bedtimestory/issues/7)). Every pull
request now proves that signed-in routes work, that unsigned calls are
refused, and that no one can read another person's records.

What remains is the part only Google can play: the sign-in button in a real
browser, and Google's own check of a real token. The after-release test covers
it, after the fact. One addition would cover it before a release. It is not
built yet.

- **A staging copy at a fixed address.** A branch named `staging` would have
  an address that never changes, added to the OAuth client beside the live
  one, with a Neon database branch of its own. Sign-in could then be tried by
  hand before a change reaches `master`.

### Repository settings this relies on

Two settings on GitHub make the steps above binding and not just a habit:

- **Settings → Branches:** protect `master`. Require a pull request before
  merging, and require the four checks to pass.
- **Settings → General → Pull Requests:** automatically delete head branches.

## Deploying

Both halves deploy when `master` changes ✅

A merged pull request is what changes `master`, and one Vercel build then
publishes both halves. See [How a change ships](#how-a-change-ships).

Vercel reads `vercel.json`:

- `outputDirectory: "frontend"` publishes `frontend/` at the site root.
- `framework: null` stops Vercel treating the whole project as a FastAPI app,
  which would send every request, pages included, to the function.
- Any `.py` file under `api/` becomes a function. There is one, `api/index.py`.
- The `rewrites` entry sends every `/api/...` path to that one function.
- `regions: ["sin1"]` runs the function in Singapore, beside the Neon database.
  Vercel's default is Washington, which would put an ocean between the backend
  and its database on every query.

`.vercelignore` must **not** list `app/`, `requirements.txt` or
`.python-version`: the function needs all three to build.

### If the Vercel link ever breaks

Linking is **two separate steps**, and doing only the first is the usual cause of
"connected, but pushes do nothing":

1. <https://github.com/settings/installations> → **Vercel** → **Configure** →
   *Repository access* → add `ai-app-bedtimestory` → **Save**
2. Vercel → Project → **Settings → Git** → connect the repository

Making the repo public will **not** substitute for this — Vercel needs the
GitHub App for webhooks, and the webhook is what turns a push into a deploy.

Linking subscribes to **future** pushes; it does not build the current commit.
After linking, the site keeps serving the previous build until the next push, so
verify against the deployed bytes rather than the dashboard badge:

```bash
curl -s https://ai-app-bedtimestory.vercel.app/config.js | grep escapeHtml
```

### If you ever rebuild from scratch

With one origin there is no longer a circular dependency between the pages and
the backend. The steps, in order:

1. **Vercel** — import the repository as a project. The first build publishes
   the pages; the function will fail until step 4, which is expected.
2. **Neon** — in the Vercel project, open **Storage**, create or pick a Neon
   database and connect it for Production and Preview. That sets `DATABASE_URL`
   without anyone copying a password.
3. **Tables** — in the Neon console, open **SQL Editor** and run the six files
   in `sql/` in order.
4. **Settings** — add `GEMINI_API_KEY`, `GEMINI_MODEL`, `GOOGLE_CLIENT_ID` and
   `ADMIN_EMAIL` under Environment Variables, for Production and Preview.
5. Create the OAuth client (above) with the production address as an
   **authorized JavaScript origin**, and put the client ID in
   `frontend/config.js`.
6. Redeploy, then open `/api/healthz`. Both values should be `true`.

`DATABASE_URL` from the integration is Neon's **pooled** address. The pooler
hands each transaction to whichever server connection is free, so
`app/database.py` connects with `prepare_threshold=None`: a statement prepared
on one connection would not exist on the next.

## Known limits

Honest edges of a single-turn, ungrounded app — not bugs:

- **No memory.** The same question twice gives the same answer; the model doesn't
  know it just replied.
- **No grounding.** Asked "who won the world cup" in August 2026, it named the
  2022 tournament. Its training data ends earlier and nothing supplies current
  facts.
- **No clarifying questions.** Ambiguous prompts get hedged answers covering every
  interpretation, because there's no next turn in which to ask.
- **No walk-up use.** Sign-in is required to generate anything. That was a real
  property of the earlier version and it is gone — the trade is recorded in
  `PRD.md` §5.1.
- **Verification costs a round trip.** Every authenticated request makes one
  outbound call to Google's certs endpoint; google-auth doesn't cache them.
  Invisible next to a Gemini call, measurable on `/history`.

## Tuning the output

`CHAT_SYSTEM_PROMPT` and `STORY_SYSTEM_PROMPT` in
`app/services/gemini_service.py` shape the output far more than any code change.
Predict what an edit will do *before* running it, then compare — that gap is
where the learning is.

## Adding a third app

1. A system prompt constant in `gemini_service.py`
2. A `<name>_service.py` with save + fetch, both taking a `user_id`
3. Schemas in `schemas.py`
4. A page in `frontend/`, and a card on the hub in `frontend/index.html`
5. A `sql/00N_create_<name>.sql`, with a nullable `user_id REFERENCES users(id)`
   and a `(user_id, id DESC)` index
6. Routes in `main.py`, each taking `user: CurrentUser = Depends(current_user)`

Skip steps 2, 5 or 6's dependency and the new app is the one that leaks
everyone's data — which is exactly what `/stories` did before sign-in existed.

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `Failed to fetch` in the browser, **nothing in the backend log** | CORS blocked the preflight — the request never arrived | Check `FRONTEND_ORIGINS` matches the frontend origin exactly, scheme and port included |
| New routes 404, edits do nothing, **no access-log lines** | A stale uvicorn worker is still serving — killing by port only kills the listener and the reloader respawns it, and the worker's command line says `spawn_main`, not `uvicorn` | Ask the running server what it is: `curl localhost:8000/openapi.json`. Kill by matching `uvicorn\|spawn_main`, then confirm port 8000 is free. `Reloading...` in the log is a claim, not a confirmation — `grep -c "Started server process"` must *increase* |
| `KeyError: 'GEMINI_API_KEY'` | No `.env` in the project root | `cp .env.example .env` and fill it in |
| `ModuleNotFoundError: No module named 'requests'` at startup | `google-auth` installed without its extra | The pin must be `google-auth[requests]`. Re-run `pip install -r requirements.txt` |
| Every sign-in fails, `401`, nothing obviously wrong | `GOOGLE_CLIENT_ID` doesn't match the token's `aud` | It must be identical in `.env`, Vercel's environment variables, **and** `frontend/config.js` |
| `origin_mismatch` when the Google button is clicked | The page's origin isn't authorized on the OAuth client | Add it as an **authorized JavaScript origin** — no trailing slash, no path. Allow ~5 min to propagate |
| Signed in fine, `/admin/usage` says "for the app owner only" | Signed in as a different Google account than `ADMIN_EMAIL` | Check which Chrome profile the browser used, then sign out and back in |
| The Google button never appears | `accounts.google.com` blocked by a content blocker or network | The page says so where the button would be — there's no fallback |
| The Google button renders as a bare "G" icon | Its container has no width basis, so Google's iframe collapses | `#g-signin` needs a `min-width`. `renderButton`'s `width` option is a hint the iframe can't honour when the flex item has no size |
| Looks like a second sign-in prompt on every page | One Tap (`prompt()`) was reintroduced, or you're seeing the personalised button | Check for a real call, not comment text: `grep` matches the comment explaining its removal, and `Function.toString()` preserves comments. Strip them first |
| `/healthz` shows `postgres: false` | Container not running | `docker start ai-apps-pg` |
| Request hangs ~10s then 502 | Postgres unreachable; Windows blackholes the closed port | Start the container. `connect_timeout=10` makes this fail in seconds, not forever |
| Every `/api/...` call on Vercel answers `500`, pages load fine | The function failed to start, almost always a missing environment variable | Vercel → project → Logs shows the `KeyError`. Add the variable, then redeploy: a variable only reaches deployments made after it was saved |
| A page on Vercel shows JSON or `{"detail":"Not Found"}` | Vercel applied its FastAPI preset and sent every request to the function | `"framework": null` must stay in `vercel.json` |
| `ModuleNotFoundError: No module named 'app'` | Ran a script by path | `python -m scripts.smoke_gemini` from the project root |
| Frontend server won't start on 3000 | Docker Desktop holds that port | Use 5500 |
| Vercel API returns bare `401` | Truncated token paste | A Vercel token is 60 characters |

## More

- `PRD.md` — scope, open decisions, milestones, risks

`CLAUDE.md` is referenced in some commit messages. It is **local working notes**
— account names, resource ids and operational detail — and is deliberately not
published, so it is not in this repo. Everything needed to run, deploy and debug
this project is in this file.

## Licence

MIT. You may use, copy and change this code, provided the copyright notice stays
with it. See [`LICENSE`](LICENSE).
