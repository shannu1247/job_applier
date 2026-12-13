# Job Applier

A personal AI job-hunting assistant: analyze jobs, write short cold emails, send them from your Gmail, fill application forms for your review, follow up politely, and keep `Job_Application_Tracker.xlsx` up to date. **Nothing is sent or submitted without your approval.**

- Design and decisions: [docs/PLAN.md](docs/PLAN.md)
- Progress and how each phase was tested: [docs/CHECKLIST.md](docs/CHECKLIST.md)
- Gmail setup: [docs/SETUP_GOOGLE.md](docs/SETUP_GOOGLE.md)

## What it does

| Page | What you do there |
|---|---|
| Dashboard / Analytics | Applied, response and interview rates, applications per week, what needs you |
| My Profile, Resume Management | Your facts (the only source for emails and forms), resumes (PDF) |
| Job Analyzer | Paste a job post (or its link): requirements, match score per resume |
| Cold Email Generator | A short, formal email from your real facts; edit, then approve and send through Gmail |
| Job Application Automation | The browser helper opens the application page, fills what it knows, you review every field and approve; submit is pressed once |
| Application Tracker | Every application, its status, and your outcome (reply, interview, rejection…) |
| Excel Job Tracker | Download the workbook, edit your outcome columns in Excel, upload, preview, apply |
| Follow-up Emails | Plan a polite follow-up in the same Gmail conversation, review, send |
| Email History, Settings | Everything sent; connect or disconnect Gmail |

LinkedIn is analyze-only (paste the text) and is never filled automatically. CAPTCHAs and logins are never bypassed: you finish those in the browser window.

## Setup (Windows)

Everything installs **inside the project**: Python packages in `.venv`, Node packages in `frontend/node_modules`, the Playwright browser inside `.venv`. Postgres and Redis run in Docker. Nothing is installed globally.

```powershell
# 1. Python venv (once)
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
$env:PLAYWRIGHT_BROWSERS_PATH="0"; .venv\Scripts\python.exe -m playwright install chromium

# 2. Settings (once): copy, then fill in. .env.example explains every value and
#    how to generate the secrets (JWT_SECRET, TOKEN_ENCRYPTION_KEY, BROWSER_WORKER_TOKEN).
copy .env.example .env

# 3. Frontend packages (once)
cd frontend; npm install; cd ..

# 4. Start everything: database, Redis, API, worker, web page and browser helper
powershell -ExecutionPolicy Bypass -File scripts\start.ps1 -Build

# 5. Create your login (asks for a password, min 10 characters)
cd backend; ..\.venv\Scripts\python.exe -m app.cli create-user --email you@example.com; cd ..
```

Then open **http://localhost:8080** (use `localhost`, not `127.0.0.1`).

## Daily use (runs on this laptop)

| What | How |
|---|---|
| Start (and open the app) | `powershell -ExecutionPolicy Bypass -File scripts\start.ps1` |
| Stop | `powershell -ExecutionPolicy Bypass -File scripts\stop.ps1` |
| After changing the code | `scripts\start.ps1 -Build` |
| Back up | `powershell -ExecutionPolicy Bypass -File scripts\backup.ps1` |

- The containers restart by themselves when Docker Desktop starts. The browser helper does not: `start.ps1` opens it in a minimized window.
- Start at sign-in: Docker Desktop has "Start when you sign in" on, and a shortcut in the Windows Startup folder (`shell:startup` → `Job Applier.lnk`) runs `start.ps1 -NoOpen` (everything, without opening the browser). Delete the shortcut to stop this.
- `.env` has `ENVIRONMENT=production`: secure cookies, no API docs, the app refuses to start with weak settings. Every port is bound to `127.0.0.1`, so nothing is reachable from your network.
- The web container (nginx, port 8080) serves the built app and passes `/api` to the API. Port 8000 stays open on this laptop only because Google sends you back to `http://localhost:8000/api/v1/integrations/google/callback` after **Connect Gmail**.
- Health: http://localhost:8080/api/v1/health

**Developing** (hot reload): set `ENVIRONMENT=development` in `.env`, `docker compose up -d api`, then `cd frontend; npm run dev` -> http://localhost:5173 (API docs at http://localhost:8000/docs).

### Backups

`scripts\backup.ps1` writes `backups\job-applier-<date-time>\` with `db.dump` (the database) and `files.tar.gz` (resumes, screenshots, Excel), and keeps the newest 14. They hold your personal data, so keep them private. This folder is inside OneDrive, so OneDrive uploads it to your account too. `backups/` is git-ignored.

Restore (replaces the current data):

```powershell
docker compose stop api worker web
$b = "backups\job-applier-YYYY-MM-DD_HHMM"
docker cp "$b\db.dump" "$(docker compose ps -q postgres):/tmp/db.dump"
docker compose exec -T postgres sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists /tmp/db.dump'
docker run --rm -v job-applier_appdata:/data -v "${PWD}\${b}:/backup:ro" alpine sh -c "rm -rf /data/* && tar xzf /backup/files.tar.gz -C /data"
docker compose up -d
```

### Gmail (sending)

Follow [docs/SETUP_GOOGLE.md](docs/SETUP_GOOGLE.md) once, put `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` in `.env`, restart the API (`docker compose up -d api`), then **Settings → Connect Gmail**. The app asks only for permission to send (it cannot read your mailbox).

### Browser helper (filling application forms)

The helper runs on your computer, not in Docker, so you can see the browser window and finish CAPTCHAs or logins yourself.

```powershell
# BROWSER_WORKER_TOKEN must be in .env (32+ characters, same value the API uses)
$env:PLAYWRIGHT_BROWSERS_PATH="0"; .venv\Scripts\python.exe -m browser_worker
```

Keep that window open while you use **Job Application Automation**. The page says whether the helper is reachable. The API in Docker finds it at `http://host.docker.internal:8765`.

A safe first try: pick a saved job with a Greenhouse or Lever link, press **Open and fill**, look at every field in the app and in the browser window, then press **Cancel** (nothing is submitted).

## Safety rules the code enforces

- Emails go out only after **Approve and send**; each click has an idempotency key, so a double click or retry never sends twice. An unclear Gmail answer becomes "check needed", never retried by itself.
- Website forms are submitted only after **Approve and submit**, once. "Submitted" needs the site's confirmation or yours.
- Follow-ups stop once you record a reply or outcome; at most 2 per email.
- Your outcome columns (Excel and the tracker) are written only by you.
- Secrets live only in `.env`; Gmail tokens are stored encrypted; logs never contain tokens, email text, addresses or phone numbers.
- Rate limits (Redis): login 10 tries per 15 min per email (30 per IP), AI requests 60/hour, sends and submissions 30/hour, uploads 30/hour.
- Login cookie is httpOnly + SameSite=Lax with a CSRF token on every change; every query is scoped to your user; security headers on every API response; production refuses to start with a weak `JWT_SECRET`, `CORS_ORIGINS=*` or rate limits off.
- Containers: ports bound to 127.0.0.1 only, API and worker run as a non-root user with no Linux capabilities and `no-new-privileges`.

## Tests

```powershell
.venv\Scripts\python.exe -m pytest backend                   # needs Postgres (docker compose up -d postgres); uses a separate jobapplier_test DB
.venv\Scripts\python.exe -m pytest backend -m integration    # needs `docker compose up -d`
.venv\Scripts\python.exe -m pytest backend/tests/live -m live  # 2 real LLM calls (needs GROQ_API_KEY)
$env:PLAYWRIGHT_BROWSERS_PATH="0"; .venv\Scripts\python.exe -m pytest -c browser_worker/pytest.ini --rootdir .   # browser helper, real Chromium on local HTML forms
cd backend; ..\.venv\Scripts\python.exe -m tests.fixtures.record_jds  # re-record sample LLM answers after a prompt change
cd frontend; npm test; npm run typecheck; npm run build
```

## Costs

Free by default: Groq free tier for the LLM, Gmail API (free), local Postgres/Redis/Playwright. Claude (Anthropic) can be switched on in `.env` as a paid option.
