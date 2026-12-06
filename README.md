# Job Applier

A personal AI job-hunting assistant: analyze jobs, write short cold emails, send from your Gmail, fill application forms for your review, and keep `Job_Application_Tracker.xlsx` up to date. Nothing is sent or submitted without your approval.

- Design and decisions: [docs/PLAN.md](docs/PLAN.md)
- Progress: [docs/CHECKLIST.md](docs/CHECKLIST.md)

## Setup (Windows)

Everything installs **inside the project**: Python packages in `.venv`, Node packages in `frontend/node_modules`. Postgres and Redis run in Docker. Nothing is installed globally.

```powershell
# 1. Python venv (once)
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt

# 2. Settings (once): copy and fill in as phases need them
copy .env.example .env

# 3. Frontend packages (once)
cd frontend; npm install; cd ..

# 4. Start Postgres, Redis, API and worker
docker compose up -d --build

# 5. Create your login (asks for a password, min 10 characters)
cd backend; ..\.venv\Scripts\python.exe -m app.cli create-user --email you@example.com; cd ..

# 6. Start the UI  -> http://localhost:5173
cd frontend; npm run dev
```

API docs: http://localhost:8000/docs · Health: http://localhost:8000/api/v1/health/ready

## Tests

```powershell
.venv\Scripts\python.exe -m pytest backend                   # needs Postgres (docker compose up -d postgres); uses a separate jobapplier_test DB
.venv\Scripts\python.exe -m pytest backend -m integration    # needs `docker compose up -d`
.venv\Scripts\python.exe -m pytest backend/tests/live -m live  # 2 real LLM calls (needs GROQ_API_KEY)
cd backend; ..\.venv\Scripts\python.exe -m tests.fixtures.record_jds  # re-record sample LLM answers after a prompt change
cd frontend; npm test; npm run typecheck; npm run build
```

## Costs

Free by default: Groq free tier for the LLM, Gmail API (free), local Postgres/Redis/Playwright. Claude (Anthropic) can be switched on in `.env` as a paid option.
