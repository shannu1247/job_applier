# Implementation checklist

Rule: a phase is ticked only when its tests have actually run and passed.

| Phase | Status | Tested how |
|---|---|---|
| 1. Architecture and project setup | ✅ done 2026-12-05 | backend 20 unit + 2 integration, frontend 6, typecheck, build, ruff |
| 2. Database design and backend APIs | ✅ done 2026-12-05 | backend 83 tests (DB tests on real Postgres), Docker end-to-end smoke, ruff |
| 3. Frontend dashboard and profile | ✅ done 2026-12-05 | frontend 25 tests, typecheck, build, live login/profile check through the Vite proxy |
| 4. Resume upload and parsing | ✅ done 2026-12-05 | backend 115 tests (3 sample resume layouts + bad files), frontend 33 tests, live Docker upload check |
| 5. Job description analysis | not started | |
| 6. Resume matching engine | not started | |
| 7. Cold email generation | not started | |
| 8. Gmail OAuth and sending | not started | |
| 10. Excel tracker (moved before 9) | not started | |
| 9. Playwright automation | not started | |
| 11. Follow-ups | not started | |
| 12. Analytics | not started | |
| 13. Security, Docker, deployment | not started | |

## Phase 1 details
- [x] Own git repo in `Job_Applier` (`main` branch), `.gitignore`, `.gitattributes` (LF line endings)
- [x] `.venv` with all backend packages; Chromium for Playwright inside the venv
- [x] Settings from env (`backend/app/core/config.py`), `.env.example`
- [x] JSON logging with secret/email/phone redaction
- [x] `/api/v1/health` (liveness) and `/api/v1/health/ready` (Postgres + Redis), generic 500 handler
- [x] Celery app with `system.ping` task
- [x] Frontend shell: React + TS + Tailwind v4 + shadcn-style UI, sidebar for all pages, responsive, live system status
- [x] Unit tests: backend 20 passed, frontend 6 passed; typecheck and production build pass
- [x] Docker compose stack (postgres 17, redis 7, api, worker) up and healthy; Vite proxy → API checked
- [x] Integration tests: readiness with real Postgres+Redis, Celery round trip (2 passed)
- [x] ruff lint + format clean

## Phase 2 details
- [x] 21 tables (SQLAlchemy 2.0) + Alembic migrations (2 revisions); `alembic check` and a test confirm models = migrations
- [x] Agent-owned `applications` and user-owned `application_outcomes` in separate tables
- [x] Stable application ids `APP-000001` from a Postgres sequence
- [x] Login: argon2 passwords, JWT in httpOnly cookie, CSRF double-submit header, `python -m app.cli create-user`
- [x] APIs: auth, profile (+ skills/projects/experiences/educations/achievements), jobs, applications (list/filter, events, outcome, stage)
- [x] Duplicate detection: job fingerprint (company/title/URL normalisation), one application per (job, method)
- [x] Tracker rules: sent only with Gmail message id, submitted only with site signal/user confirmation, failures in `attempt_status`, pipeline never goes back
- [x] Tests: spec §13 cases 1–7 at service level, user isolation, CSRF, expired/tampered tokens, validation
- [x] API container runs migrations at start; end-to-end smoke through Docker
- Note: no separate "repositories" folder; services hold the queries and every one filters by `user_id`.
- Deferred to Phase 13 (as planned): login rate limiting.

## Phase 3 details
- [x] Login page; every app page needs login; return to the page you wanted after login (only same-app paths)
- [x] Expired session (any 401) sends you back to the login page; logout button + email in the sidebar
- [x] Frontend sends `X-CSRF-Token` (from the `ja_csrf` cookie) on every change; never on reads
- [x] My Profile page: personal details form (blank = cleared, year checked) + add/edit/delete for skills, projects, experience, education, achievements
- [x] Delete always asks for confirmation; items from a resume show a "From resume" badge (filled in Phase 4)
- [x] Server errors shown in plain words (validation, duplicate skill, network down)
- [x] Tests: login/redirect/wrong password/logout/expired session, CSRF header, profile save/validation/add/edit/delete/cancel
- [x] Live check: login, profile save, skill add, duplicate 409, bad URL 422, no-CSRF 403, logout via `localhost:5173` (temp user deleted)
- Note: run `npm test` from PowerShell; under Git Bash on this PC Vitest can load twice ("failed to find the current suite").
- Note: the dashboard stays a shell until Phase 12 (analytics).

## Phase 4 details
- [x] Upload checks: PDF only (real `%PDF` content, not just the name), max 5 MB, max 10 pages, no password-protected or damaged files
- [x] Same file twice → refused (409) with the existing resume's id; duplicates are per user
- [x] Files stored as `storage/resumes/<user>/<resume id>.pdf` (the uploaded name is never used as a path); download returns the exact bytes
- [x] First resume becomes the default; "make default", rename, re-read, delete (file removed, another resume becomes default)
- [x] Reader: PyMuPDF lines with layout hints (bold, indent, links behind words) → rule-based sections, contact, skills, projects, experience, education, achievements
- [x] Scanned (image-only) PDFs are kept but marked "could not read" with a clear reason
- [x] Review screen: tick/edit every item; nothing is saved until you press "Add"; existing profile items are never changed; repeats are skipped; items get a "From resume" mark
- [x] Tests on 3 different layouts (LaTeX-style, plain Word-style without bold, two-line headers) + scanned, encrypted, damaged, too long, too large
- [x] Docker: storage folder now owned by the app user (was a permission error); the empty `appdata` volume was recreated
- [x] Log redaction no longer mistakes ids in URLs for phone numbers
- Note: two-column resume layouts may read in the wrong order; the review step catches this. Phase 5 can add an LLM pass for hard layouts.
- Note: parsing runs inside the upload request (well under a second), not in the worker queue as first planned; simpler, and fast enough.
