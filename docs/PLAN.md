# Job Applier — Architecture and Implementation Plan

Status: **PROPOSAL — waiting for approval. No code written yet.**
Date: 2026-12-05

This document answers the 10 items in section 15 of the spec. It is written in simple English on purpose.

---

## 0. Main ideas (read this first)

1. **PostgreSQL is the only source of truth.** Excel is a report made from the database. It is never the other way round, except for the user-owned columns when you upload an edited workbook.
2. **Nothing goes out without your click.** Every email and every form submit has a state machine. The only way to reach "send" or "submit" is an `approve` API call that comes from you in the UI. No background job can do it alone.
3. **"Done" means confirmed.** An email counts as sent only when Gmail returns a message id. An application counts as submitted only when the website shows a success signal, or when you confirm it yourself (and that is recorded as "user-confirmed").
4. **LLMs only where language is needed.** LLMs do: reading job text, writing and rewriting emails, writing answers to custom questions, and parsing hard resume sections. Code does: scoring, word counts, duplicate checks, Excel, dates, and status rules.
5. **Facts come only from your profile.** Every generated email and answer is checked by code: any skill, project, company or number it mentions must exist in your profile or in the job text. If not, it is rejected and generated again.
6. **Agent fields and user fields live in different tables.** Agent data goes in `applications`. Your outcome, recruiter response, interview date and notes go in `application_outcomes`. A sync job can only write to `applications`, so it cannot overwrite your values.

---

## 1. Requirements analysis — risks and things to decide

| # | Topic | What I found | My recommendation |
|---|---|---|---|
| R1 | **LinkedIn auto-apply** | LinkedIn's User Agreement forbids bots and automated actions on its site. Accounts get restricted. Easy Apply also runs inside your logged-in session. | For LinkedIn: **analyze only** (paste the post or URL text). Never auto-fill on linkedin.com. Show "Open in browser and apply manually", then you mark it as submitted. |
| R2 | **Workday** | Every company has its own Workday site. Most need an account per company, email checks and 4–6 pages. Some show CAPTCHA. | Build it last (Phase 9c). Fill page by page. Stop and hand over to you on login, MFA or CAPTCHA. |
| R3 | **Browser waits for your approval** | The form is filled, then the browser must stay open until you approve. A normal Celery job cannot keep a browser open across requests. | A separate **browser worker** process keeps live sessions in memory (time limit 20 min). It runs on your Windows machine in **headed** mode (you can see it), so you can finish CAPTCHA or MFA by hand. It does not run inside Docker. |
| R4 | **Gmail OAuth "Testing" mode** | A Google Cloud app in "Testing" status gives refresh tokens that expire after 7 days. | Option A: stay in Testing and reconnect each week (simple). Option B: set the app to "In production" without verification (fine for 1 user; you see an "unverified app" warning once). I recommend B. |
| R5 | **Gmail scope** | `gmail.send` is enough to send emails and attachments. Reading replies needs `gmail.readonly`, which is a *restricted* scope (needs a security review if published). | Use only `gmail.send`. We will **not** read your inbox. You mark replies yourself (this also matches your rule "never assume a result"). |
| R6 | **Follow-up threading** | To make a follow-up show as a reply on the recruiter's side, we need the first email's `Message-ID` header. Reading it back needs a read scope. | We create our own `Message-ID` when we build the first email and save it. Follow-ups send `In-Reply-To` + `References` + `threadId`. **To check in Phase 8:** does Gmail keep our Message-ID? If not, fall back to `threadId` only (it still threads in *your* Sent box). |
| R7 | **Success detection on websites** | Sites show success in different ways (new URL, "Thank you" text, toast). | Each adapter has success rules. If none match, the status becomes `submission_unconfirmed` → you confirm or reject in the UI. It is never assumed. |
| R8 | **Sent twice by mistake** | Double click, network retry or worker crash could send twice. | An idempotency key per email draft, a DB lock on the draft row, a `sending` state, and a unique constraint on (job, recipient) for sent emails. If a crash happens while `sending`, the state becomes `needs_check` and is **never auto-retried**. |
| R9 | **Excel file lock** | If the workbook is open in Excel on Windows, saving fails. | Always write to a temp file and then atomic-rename. If locked: keep the DB record, log the error in `excel_sync_runs`, retry later. No data is lost because the DB is the truth. |
| R10 | **LLM choice and cost** | User decisions 2026-12-05: strongest reasoning model, no Ollama, **free of cost**. | Default = **Groq free tier**, strongest reasoning model there (`openai/gpt-oss-120b`; re-checked against Groq's live model list on 2026-12-06 in Phase 5: still the strongest available). Free-tier rate limits are fine for one user. Anthropic Claude is an optional paid provider behind the same `LLMProvider` interface (`LLM_PROVIDER=anthropic`). Model comes from `.env` only. |
| R11 | **Single user or multi-user** | The spec says "my" assistant, but also asks for "user data isolation". | Build single-user first, but every table has `user_id` and every query filters by it. Adding more users later is then easy. |
| R12 | **Your git repo** | `Job_Applier` is inside a git repo that starts at `C:\Users\mshan` (your whole home folder). | Run `git init` inside `Job_Applier` so it has its own repo. Never commit `.env`. |

---

## 2. Overall architecture

```
                         ┌──────────────────────────────┐
  Browser (you)  ───────▶│  React + TS + Tailwind +     │
                         │  shadcn/ui + Recharts (Vite) │
                         └──────────────┬───────────────┘
                                        │ HTTPS, httpOnly cookie (JWT)
                         ┌──────────────▼───────────────┐
                         │        FastAPI (api)         │
                         │  routers → services → repos  │
                         │  Orchestrator + agents       │
                         └───┬──────────┬─────────┬─────┘
                             │          │         │
                 ┌───────────▼┐   ┌─────▼────┐  ┌─▼────────────────┐
                 │ PostgreSQL │   │  Redis   │  │ File storage     │
                 │ (truth)    │   │ queue +  │  │ resumes/, excel/ │
                 └───────────▲┘   │ rate lim │  │ screenshots/     │
                             │    └─────┬────┘  └──────────────────┘
                 ┌───────────┴──────────▼─────────┐
                 │ Celery worker                  │  resume parse, LLM calls,
                 │                                │  Gmail send, Excel sync
                 └────────────────────────────────┘
                 ┌────────────────────────────────┐
                 │ Browser worker (host, headed)  │  Playwright sessions, kept
                 │ small FastAPI on 127.0.0.1     │  alive while you review
                 └────────────────────────────────┘
        External: Groq API · Google OAuth + Gmail API
```

- **api**: FastAPI. Short requests. Long work is sent to Celery.
- **worker**: Celery + Redis. Resume parsing, LLM generation, Gmail sending, Excel sync.
- **browser-worker**: its own small process on your machine. The API talks to it over `127.0.0.1` with a shared secret. It holds open Playwright contexts by `session_id`.
- **Storage**: a local folder (mounted volume). Behind a `Storage` interface so S3 can be added later.

Layering inside the backend: `routers` (HTTP only) → `services` (business rules, state machines) → `repositories` (SQLAlchemy) → `models`. Agents are called only from services, through the orchestrator.

---

## 3. Database schema (PostgreSQL)

All tables have `id UUID PK`, `created_at`, `updated_at` (timestamptz). Every user-data table has `user_id FK → users` with an index. Short form below.

### Identity
| Table | Key columns | Notes |
|---|---|---|
| `users` | email (unique), password_hash (argon2), is_active | login for the app itself |
| `oauth_connections` | user_id, provider='google', google_email, scopes, access_token_enc, refresh_token_enc, expires_at, revoked_at | tokens encrypted with Fernet; UNIQUE(user_id, provider) |

### Profile (single source of truth for facts)
| Table | Key columns |
|---|---|
| `candidate_profiles` | user_id UNIQUE, full_name, email, phone, location, college, degree, specialization, grad_year, github_url, linkedin_url, portfolio_url |
| `skills` | profile_id, name, canonical_name, category (language/framework/tool/concept), proficiency NULL, source (resume/manual) — UNIQUE(profile_id, canonical_name) |
| `projects` | profile_id, title, description, tech_stack TEXT[], url, highlights JSONB |
| `experiences` | profile_id, kind (internship/job), company, role, start_date, end_date, description, tech_stack TEXT[] |
| `educations` | profile_id, institution, degree, field, start_year, end_year, grade |
| `achievements` | profile_id, title, description, date |

### Resumes
| Table | Key columns |
|---|---|
| `resumes` | user_id, label, original_filename, storage_path, sha256 (UNIQUE per user), size_bytes, is_default, parsed_json JSONB, parse_status | partial unique index: one `is_default=true` per user |

### Jobs
| Table | Key columns |
|---|---|
| `jobs` | user_id, company_name, company_norm, title, title_norm, job_type, location, source_platform, application_url, url_norm, recruiter_name, recruiter_email, fingerprint, status_hint — **UNIQUE(user_id, fingerprint)** |
| `job_descriptions` | job_id, raw_text, extracted JSONB (validated `JobAnalysis`), required_skills TEXT[], preferred_skills TEXT[], min_years, education_req, extractor_model, prompt_version |
| `job_matches` | job_id, resume_id, score INT 0–100, breakdown JSONB, matched_skills, missing_skills, suggestions JSONB, scorer_version |

`fingerprint` = hash of normalized company + normalized title + (normalized URL **or** normalized location). This lets the same company with different roles get separate records, but the same job twice is caught.

### Applications (agent-owned)
| Table | Key columns |
|---|---|
| `applications` | **public_id** (stable, e.g. `APP-000123`, UNIQUE), user_id, job_id, method (cold_email/website), resume_id, pipeline_status, email_sent BOOL, email_sent_at, submitted BOOL, submitted_at, submission_confirmation (site_signal/user_confirmed), date_applied, short_description, match_score — **UNIQUE(user_id, job_id, method)** |
| `application_events` | application_id, type (created, email_drafted, email_approved, email_sent, email_failed, form_filled, submit_approved, submitted, submit_failed, outcome_changed, excel_synced…), payload JSONB, actor (agent/user/system) — append-only history |

### Outcomes (user-owned — separate on purpose)
| Table | Key columns |
|---|---|
| `application_outcomes` | application_id UNIQUE, outcome (pending, recruiter_replied, assessment_received, interview_scheduled, rejected, selected, no_response), recruiter_response TEXT, interview_date DATE, assessment_details TEXT, notes TEXT, followup_info TEXT, updated_by_user_at |

Only the "update outcome" API and the "Excel upload" API can write here. The sync code has no repository method that writes to this table.

### Emails
| Table | Key columns |
|---|---|
| `emails` | user_id, application_id NULL, job_id, kind (cold/followup), parent_email_id NULL, to_email, subject, body, style, word_count, status (draft/approved/sending/sent/failed/needs_check), idempotency_key UNIQUE, gmail_message_id, gmail_thread_id, rfc_message_id, error, approved_at, sent_at, generation_meta JSONB — partial UNIQUE(user_id, job_id, lower(to_email)) WHERE kind='cold' AND status IN ('sending','sent') |
| `email_attachments` | email_id, resume_id, filename, sha256 |
| `followups` | application_id, original_email_id, interval_days, due_at, status (scheduled/drafted/sent/cancelled), followup_email_id |

### Browser automation
| Table | Key columns |
|---|---|
| `automation_runs` | application_id, adapter (greenhouse/lever/workday/generic), status (started, filling, awaiting_approval, submitting, submitted, unconfirmed, blocked_captcha, blocked_login, failed, manual), fields JSONB (field → value → source), screenshots TEXT[], error |

### Excel
| Table | Key columns |
|---|---|
| `excel_sync_runs` | user_id, direction (export/import), status, rows_written, rows_changed, backup_path, error, started_at, finished_at |
| `excel_import_changes` | sync_run_id, application_id, field, old_value, new_value, applied BOOL, reason |

Migrations: **Alembic**.

---

## 4. API endpoints (all under `/api/v1`, all need login except auth)

**Auth**: `POST /auth/login`, `POST /auth/logout`, `GET /auth/me` (first user created by a CLI command, not an open signup page)

**Profile**: `GET/PUT /profile`, CRUD `/profile/skills|projects|experiences|educations|achievements`

**Resumes**: `POST /resumes` (upload PDF) · `GET /resumes` · `GET /resumes/{id}` · `GET /resumes/{id}/download` · `DELETE /resumes/{id}` · `POST /resumes/{id}/default` · `POST /resumes/{id}/parse` · `POST /resumes/{id}/apply-to-profile` (you review the extracted data, then merge)

**Jobs**: `POST /jobs/analyze` (text and/or URL → `JobAnalysis` preview, plus duplicate warning) · `POST /jobs` (save) · `GET /jobs` · `GET/PATCH/DELETE /jobs/{id}` · `POST /jobs/{id}/match` · `GET /jobs/{id}/match`

**Cold email**: `POST /emails/drafts` {job_id, to_email, style, resume_id} · `GET /emails/drafts/{id}` · `PATCH /emails/drafts/{id}` (your edits; word count is re-checked) · `POST /emails/drafts/{id}/regenerate` {style?} · `POST /emails/drafts/{id}/approve-and-send` (needs an `Idempotency-Key` header) · `GET /emails` (history) · `GET /emails/{id}`

**Gmail**: `GET /integrations/google/connect` (redirect URL) · `GET /integrations/google/callback` · `GET /integrations/google/status` · `POST /integrations/google/disconnect` (revokes at Google + deletes tokens)

**Automation**: `POST /automation/runs` {url, resume_id} · `GET /automation/runs/{id}` (progress, fields, screenshots) · `PATCH /automation/runs/{id}/fields` (your edits) · `POST /automation/runs/{id}/approve-submit` · `POST /automation/runs/{id}/confirm-submitted` / `mark-not-submitted` (for unconfirmed or manual) · `POST /automation/runs/{id}/cancel`

**Applications**: `GET /applications` (filters: company, role, status, method, date range, search) · `GET /applications/{id}` · `GET /applications/{id}/events` · `PATCH /applications/{id}/outcome` (user-owned fields only)

**Follow-ups**: `GET /followups/candidates` (sent, no outcome yet, older than N days) · `POST /followups` (schedule) · `POST /followups/{id}/draft` · then the normal email approve-and-send flow

**Excel**: `GET /excel/download` · `POST /excel/sync` (rebuild now) · `POST /excel/upload` (returns a diff preview) · `POST /excel/imports/{run_id}/apply` · `GET /excel/sync-runs`

**Analytics**: `GET /analytics/summary` · `GET /analytics/timeseries?bucket=week` · `GET /analytics/status-breakdown`

**Settings**: `GET/PUT /settings` (LLM model, follow-up default days, email signature, word limits)

---

## 5. Agent architecture

Each agent is a plain Python class with one job, typed input and typed output (Pydantic). The **orchestrator** is a service that calls agents in order and writes events. It is a simple step pipeline, not an LLM that decides what to do. No LangGraph is needed for this; it can be added later if needed.

| Agent | Uses LLM? | Input → Output |
|---|---|---|
| 1. JD Analyzer | Yes (extraction only) | raw text → `JobAnalysis` (company, title, skills required/preferred, years, location, type, recruiter name, recruiter email **only if it is in the text** — checked by regex against the raw text, instructions) |
| 2. Resume Analyzer | Partly | PDF → PyMuPDF text + rule-based sections → LLM fills `ResumeExtraction` → you review before it is saved to the profile |
| 3. Job Matcher | **No** | profile + resume + `JobAnalysis` → `MatchResult` with score breakdown |
| 4. Cold Email Agent | Yes (2 stages) | `JobAnalysis` + selected facts + style → `EmailDraft` |
| 5. Browser Agent | Small (custom answers, field mapping fallback) | URL + profile → filled-form preview |
| 6. Application Tracker | No | events → application state, duplicates, follow-up candidates |
| 7. Excel Manager | No | DB rows → workbook; workbook → validated diff of user fields |

**LLM layer**: `LLMProvider` interface (`complete_structured(messages, schema) -> BaseModel`). `GroqProvider` is the first one (free); `AnthropicProvider` is optional. It uses JSON-schema/tool-call output, Pydantic validation, and up to 2 repair retries. Prompts live in versioned files (`prompts/cold_email_v1.md`). Every call logs model, prompt version, tokens and latency — **never the profile contents**.

### Matching score (explainable, no LLM number)

```
score = 40·required_skill_cov + 10·preferred_skill_cov + 20·experience_fit
      + 15·project_relevance + 10·education_fit + 5·qualification_flags
```
- Skill coverage: skills are normalized through an alias table (e.g. "JS" → "javascript", "Postgres" → "postgresql").
- Experience fit: your months of relevant experience compared with `min_years`.
- Project relevance: best overlap between a project's tech stack and the JD skills.
- Education fit: degree level and field compared with the requirement.
- The breakdown is saved, and the UI shows each part and the reason for it. Resume recommendation = the resume with the highest score (ties → the default resume).

### Cold email pipeline

1. **Select facts (code)**: the top 2–3 matched skills + 1 best project or internship → an `AllowedFacts` list.
2. **Stage 1 (LLM)**: write → `{subject, greeting, body, sign_off}` in the chosen style. The prompt contains only `AllowedFacts` + JD summary.
3. **Stage 2 (LLM)**: rewrite for natural flow. Same `AllowedFacts`. It is told not to add facts.
4. **Validators (code)**:
   - word count of greeting + body + sign-off between 60 and 120 (the signature block is not counted; the rule is shown in the UI),
   - banned-phrase list (your 5 phrases + more, case-insensitive, fuzzy),
   - fact check: every capitalised term, tech word and number in the email must appear in `AllowedFacts` or the JD,
   - the subject line is ≤ 9 words.
5. If a check fails → regenerate (max 3). Still failing → show the draft with a red warning. It is never sent automatically.

---

## 6. Browser automation design

```
browser_worker/
  session_manager.py   # session_id → BrowserContext, 20-min time limit, one at a time
  adapters/base.py     # detect(url) / extract_job() / discover_fields() / fill() / submit() / success_signals()
  adapters/greenhouse.py, lever.py, workday.py, generic.py
  field_mapper.py      # label/name/aria → profile key (rules first, LLM only if unsure)
```
Flow: open → pick an adapter by URL pattern (generic as fallback) → read the JD → find fields (label text, `name`, `aria-label`, `autocomplete`, placeholder) → map them to the profile → **fill without submitting** → screenshot → status `awaiting_approval` → UI shows each field, its value and where it came from (profile/resume/LLM-generated) → you edit/approve → submit → check success signals → `submitted` or `unconfirmed`.

Stop rules: if a CAPTCHA iframe (reCAPTCHA/hCaptcha/Turnstile), a login wall, MFA or a bot block is found → status `blocked_*`, screenshot, the visible browser stays open for you to finish, and you then click "I submitted it" or "I did not". We never try to get around these.

Browser profile data (cookies) is stored in a per-user folder that is excluded from git. It is never sent to the API.

---

## 7. Gmail OAuth — how it works

1. **Your one-time setup** (I will give step-by-step help): create a Google Cloud project → enable Gmail API → OAuth consent screen (External; add yourself as a test user, or set "In production" — see R4) → create an OAuth client of type *Web application*, with redirect URI `http://localhost:8000/api/v1/integrations/google/callback` → put `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` in `.env`.
2. **Connect**: the UI calls `/connect` → the backend makes an auth URL with scope `https://www.googleapis.com/auth/gmail.send` (plus `openid email` to show which account is linked), `access_type=offline`, `prompt=consent`, PKCE, and a signed `state` linked to your session.
3. **Callback**: the backend checks `state` and exchanges the code for tokens. The tokens are **encrypted with Fernet** (key `TOKEN_ENCRYPTION_KEY` from env) and saved in `oauth_connections`. Your Gmail password never reaches this app — Google handles the login.
4. **Send**: build a MIME message (subject, body, our own Message-ID, the resume as a PDF attachment) → `users.messages.send`. If the access token has expired, refresh it first. A success response gives `id` + `threadId` → only then: `email.status = sent`, `application.email_sent = true`, event, Excel sync is queued.
5. **Errors**: 4xx/5xx/timeout before a response → `failed` (safe to retry by hand). Timeout *after* the request may have reached Google → `needs_check` (no auto retry; you check your Sent folder and mark it).
6. **Disconnect**: call Google's revoke endpoint, delete the token rows, set `revoked_at`.

---

## 8. Excel synchronization — how it works

- **File**: `storage/excel/<user>/Job_Application_Tracker.xlsx`. It has a sheet `Applications` with your 18 columns, plus a hidden column `App ID` (the stable `public_id`), plus a hidden sheet `_meta` (export time, schema version, checksum).
- **Which rows**: only applications with `email_sent = true` OR `submitted = true`. Failed tries stay in the DB and the dashboard, not in Excel.
- **Export (DB → Excel)** — every time, the whole workbook is **rebuilt from the DB**. Rows are not patched in place, so there is no row-number drift and no half-updated state:
  1. A DB change commits → an `excel_sync` task is queued (outbox row in the same transaction, so it cannot be lost).
  2. The worker reads all rows (agent fields from `applications`/`jobs`, user fields from `application_outcomes`) → builds the workbook with openpyxl: frozen header, autofilter, column widths, date formats, data-validation dropdown for Outcome, conditional colours per outcome, and S.No = row order by date.
  3. Copy the current file to `backups/` (keep the last 20) → write to a temp file → atomic rename.
  4. Save an `excel_sync_runs` row (success or error). On error (e.g. the file is open in Excel) → retry with backoff; the DB is still correct.
- **Import (your edited Excel → DB)**:
  1. Upload → find the row by `App ID` (never by row number). Rows without a valid App ID are ignored and reported.
  2. Read **only** Outcome, Recruiter Response, Interview Date, Notes. Changes to agent columns are ignored and listed as "ignored".
  3. Validate: outcome in the allowed list, a real date, text length limits.
  4. Conflict check: if the DB value was changed in the UI *after* the `_meta` export time, and the file also changed it → show it as a conflict, and you choose.
  5. Show a diff preview → you click Apply → write `application_outcomes` + events → rebuild the workbook.
- **Dashboard status link**: the dashboard status is calculated as: your outcome if it is set (not `pending`); otherwise the pipeline status (Interested → Ready → Email Sent/Submitted). So the two never disagree.

---

## 9. Security

- App login: argon2 password hash, JWT in an httpOnly + SameSite=Lax cookie, CSRF token for changing requests.
- Rate limits (Redis): login, LLM endpoints, send endpoints.
- Uploads: PDF only (magic bytes `%PDF`, not just the file extension), ≤ 5 MB, PyMuPDF opens it safely, files are stored under random names, path traversal is blocked.
- Secrets only in `.env` (and `.env.example` with no values). The frontend never sees the Groq or Google secrets.
- Logging: a structured JSON logger with a redaction filter (tokens, emails, phone numbers, Authorization headers). Email and resume text are never logged.
- Every repository method takes `user_id`. Tests check that user A cannot read user B's data.

---

## 10. Folder structure

```
Job_Applier/
├─ docs/                 PLAN.md, CHECKLIST.md, SETUP_GOOGLE.md, API.md
├─ backend/
│  ├─ app/
│  │  ├─ main.py
│  │  ├─ core/           config.py (pydantic-settings), security.py, crypto.py, logging.py, rate_limit.py
│  │  ├─ db/             base.py, session.py
│  │  ├─ models/         one file per area (profile.py, resume.py, job.py, application.py, email.py, ...)
│  │  ├─ schemas/        Pydantic API + agent I/O schemas
│  │  ├─ repositories/
│  │  ├─ services/       profile, resume, job, matching, email, gmail, application, excel, followup, analytics, orchestrator
│  │  ├─ agents/         jd_analyzer.py, resume_analyzer.py, matcher.py, cold_email.py, tracker.py, excel_manager.py
│  │  ├─ llm/            base.py, groq_provider.py, prompts/*.md
│  │  ├─ integrations/   google_oauth.py, gmail_client.py, browser_client.py
│  │  ├─ api/v1/         routers per area
│  │  └─ workers/        celery_app.py, tasks/*.py
│  ├─ alembic/
│  ├─ tests/             unit/, integration/, fixtures/ (sample resumes, JDs, HTML forms)
│  └─ pyproject.toml
├─ browser_worker/       session_manager.py, adapters/, field_mapper.py, server.py, tests/ (local HTML test forms)
├─ frontend/
│  └─ src/               pages/, components/ (ui/ = shadcn), features/<area>/, lib/api.ts, hooks/
├─ docker-compose.yml    postgres, redis, api, worker, frontend
├─ .env.example
└─ README.md
```

---

## 11. Implementation plan

I suggest **one change** to your roadmap: do the **Excel tracker (10) before Playwright (9)**. The cold email path already creates real application records, Excel is "critical", and Playwright is the riskiest phase. This way you have a fully working loop (analyze → email → send → Excel → outcomes) early.

| Phase | Delivers | "Done" means (tests) |
|---|---|---|
| 1 | Repo, docker-compose (Postgres, Redis), FastAPI skeleton, config, logging, health check, Vite+React+Tailwind+shadcn shell, CI script | `docker compose up` works; `pytest` and `npm test` run green |
| 2 | Models + Alembic, auth, repositories, profile/jobs/applications/outcomes APIs | unit + API tests, user-isolation test |
| 3 | Sidebar layout, Dashboard shell, My Profile page (all fields, CRUD lists) | component tests + manual check |
| 4 | Resume upload/validation/storage, PyMuPDF parse, review-and-merge, default, download/delete | tests on 3+ sample PDFs |
| 5 | JD Analyzer + Job Analyzer page, duplicate fingerprint | recorded-response tests (no live LLM in CI) + 1 live smoke test |
| 6 | Matcher + skill alias table + breakdown UI + resume recommendation | deterministic tests with known expected scores |
| 7 | Cold email 2-stage pipeline, validators, styles, preview/edit/regenerate UI | word-count, banned-phrase and fact-check tests; 20-JD batch check |
| 8 | Google OAuth, encrypted tokens, Gmail send with attachment, idempotency, history page | mocked Gmail tests (success/fail/timeout/duplicate) + 1 real send to your own address |
| 10 | Excel export/import, backups, diff preview, Excel Tracker page | tests 1, 3, 5, 6, 7, 8 from the spec |
| 9 | Browser worker: generic + Greenhouse + Lever adapters (9a/9b), Workday (9c) | tests on local HTML copies of forms; approval-gate test; 1 real Greenhouse dry run (stop before submit) |
| 11 | Follow-ups (candidates, schedule, draft, threaded send) | tests |
| 12 | Analytics endpoints + Recharts dashboard | tests on known numbers |
| 13 | Security pass, rate limits, full test run, Docker hardening, README | all 10 important test cases from spec §13 pass |

`docs/CHECKLIST.md` will be updated at the end of every phase with what was tested and how.

---

## 12. What you will need to provide (later, at the phase that needs it)

| Item | Phase | Where |
|---|---|---|
| `GROQ_API_KEY` (free) | 5 | console.groq.com → API Keys (no card needed) |
| Google Cloud OAuth client (ID + secret) | 8 | guide in `docs/SETUP_GOOGLE.md` |
| `TOKEN_ENCRYPTION_KEY`, `JWT_SECRET` | 2 | I will give a command to make them |
| Docker Desktop running | 1 | you already have Docker 28.1 |
| Your real resume PDF(s) | 4 | upload in the app |

---

## 13. Decisions I need from you

1. **LinkedIn**: OK with *analyze only + apply by hand* (no auto-fill on linkedin.com)?
2. **Browser worker on your machine, visible window** (not inside Docker): OK?
3. **Google app mode**: "In production, unverified" (no weekly reconnect) or "Testing" (reconnect every 7 days)?
4. **Roadmap change**: Excel (Phase 10) before Playwright (Phase 9): OK?
5. **Word count rule**: count greeting + body + sign-off, but not the signature block: OK?
6. **New git repo** inside `Job_Applier`: OK to run `git init` there?
