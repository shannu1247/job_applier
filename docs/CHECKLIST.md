# Implementation checklist

Rule: a phase is ticked only when its tests have actually run and passed.

| Phase | Status | Tested how |
|---|---|---|
| 1. Architecture and project setup | ✅ done 2026-12-05 | backend 20 unit + 2 integration, frontend 6, typecheck, build, ruff |
| 2. Database design and backend APIs | ✅ done 2026-12-05 | backend 83 tests (DB tests on real Postgres), Docker end-to-end smoke, ruff |
| 3. Frontend dashboard and profile | ✅ done 2026-12-05 | frontend 25 tests, typecheck, build, live login/profile check through the Vite proxy |
| 4. Resume upload and parsing | ✅ done 2026-12-05 | backend 115 tests (3 sample resume layouts + bad files), frontend 33 tests, live Docker upload check |
| 5. Job description analysis | ✅ done 2026-12-06 | backend 184 tests (5 recorded job posts, Groq mocked) + 2 live LLM tests, frontend 40 tests, typecheck, build, ruff, live Docker check |
| 6. Resume matching engine | ✅ done 2026-12-06 | backend 224 tests (32 matcher tests with hand-checked scores, 8 matching API tests), frontend 44 tests, typecheck, build, ruff, live Docker check |
| 7. Cold email generation | ✅ done 2026-12-06 | backend 285 tests (rules, pipeline with scripted LLM, drafts API), frontend 49 tests, typecheck, build, ruff, live batch 17/17 posts passed every rule (free daily quota ran out before the last 3), live Docker check |
| 8. Gmail OAuth and sending | ✅ done 2026-12-11 | backend 343 tests (58 new: Google client with HTTP mocked, MIME, connect/send/fail/timeout/duplicate/idempotency API tests), frontend 60 tests, typecheck, build, ruff, live Docker check, 1 real send to your own address (Gmail id saved, resume attached, application APP-000002 marked email sent) |
| 10. Excel tracker (moved before 9) | ✅ done 2026-12-11 | backend 368 tests (25 new Excel tests on real Postgres + real .xlsx files), frontend 65 tests, typecheck, build, ruff, migration check, live Docker round trip (download → edit in openpyxl → upload → preview → apply → rebuilt file) |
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

## Phase 5 details
- [x] Model re-checked against Groq's live list (2026-12-06): `openai/gpt-oss-120b` is still the strongest there; strict JSON-schema output works with it
- [x] LLM layer: `LLMProvider` interface, Groq provider with strict schema, Pydantic check, up to 2 repair retries; rate limit → "try again in N seconds"; bad key / timeout → clear 503 message
- [x] Every LLM call logs model, prompt version, tokens, latency and outcome only; checked that no job text reaches the logs (test + Docker logs)
- [x] Prompt is a versioned file (`app/llm/prompts/jd_analyzer_v1.md`); the post is sent as data between tags, and a prompt-injection line in a sample post is ignored
- [x] Code checks after the LLM: skills de-duplicated through the alias table, a required skill is never also "nice to have", recruiter email and apply link kept only if they are really in the text, years kept in 0–50, warnings for anything missing or removed
- [x] `POST /jobs/analyze` (text and/or link) previews only, with a duplicate warning (per user); `POST /jobs` saves the reviewed analysis; `POST /jobs/{id}/analyze` re-reads a saved job
- [x] Links: http/https on ports 80/443 only, every address (and every redirect) must be public, 2 MB / 15 s / 4 redirects, HTML or text only; LinkedIn refused with "paste the text" (PLAN R1); JobPosting JSON-LD used first when the page has it
- [x] Job Analyzer page: paste or link → review and edit every field and skill → save; duplicate and warning notes; saved jobs list with search, open link and delete
- [x] Recorded-response tests: 5 different fictional posts (internship, senior hybrid with injection, agency without company, alias-heavy, no contact); re-record with `python -m tests.fixtures.record_jds`
- [x] Live: real analysis through the Docker API (about 2 s), save, duplicate warning, re-analyze, delete; LinkedIn, `postgres`, `redis`, `127.0.0.1` and cloud-metadata links refused (temp user deleted)
- Note: the optional Anthropic provider is not built yet; `LLM_PROVIDER=anthropic` gives a clear "not available yet" message. Add it when you want the paid option.
- Note: the link check resolves DNS before fetching; a host that changes its DNS answer between the check and the fetch (DNS rebinding) is not fully covered. Fine for a single-user local app; revisit in Phase 13.
- Note: no app-side rate limit on `/jobs/analyze` yet (Groq's free-tier limit applies); the Redis rate limits are part of Phase 13.

## Phase 6 details
- [x] Free: scoring is fixed rules in code (no AI calls, no cost); scorer version `match-1`
- [x] Formula from the plan: 40 required skills + 10 nice-to-have + 20 experience + 15 projects + 10 education + 5 location/career stage. A part the post does not ask for is left out and the rest are scaled up, so it never counts against you
- [x] Skill evidence: skills list / project or job tech stack / named in project, job or resume text (word boundaries; "Java" is not found in "JavaScript", short names like "Go" are never searched in text) / implied (FastAPI → Python, PostgreSQL → SQL) = full credit; related only (MySQL for PostgreSQL) = half
- [x] Alias table extended (Tailwind, Spring Boot, Power BI, OOP, DSA, S3/EC2, ...), plus `IMPLIES` and `RELATED` tables in `app/domain/skills.py`
- [x] Experience: months from dated jobs, overlaps counted once, current job up to today; related work full, other work half
- [x] Education: degree level (diploma → PhD, incl. B.A./B.Com) and field (computing / engineering / science); "or related" and "or equivalent experience" handled
- [x] Every resume that could be read is scored, plus "Your full profile"; best resume is recommended (tie → default resume); unreadable resumes are left out
- [x] Each part has a plain reason; suggestions: skill in profile but not in this resume, missing skill, related skill to mention, project to lead with, years gap, relocation
- [x] `POST /jobs/{id}/match`, `GET /jobs/{id}/match` (with `stale` from a hash of the inputs, not timestamps), `match_score` in the jobs list; 409 if the job was not analyzed, 404 for other users' jobs
- [x] UI: score badge on saved jobs, "Match" panel (best resume, tabs to compare resumes, breakdown table, skill evidence chips, suggestions, Recalculate); opens by itself after saving a job and re-scores by itself when out of date
- [x] Live: 2 sample PDFs uploaded to the Docker API, real job analyzed and matched (stronger resume 83 vs 58 recommended), list score and `stale` checked (temp user deleted)
- Note: skills saved before Phase 6 keep their old `canonical_name` (e.g. "tailwind" instead of "tailwind css"); matching recomputes names itself, so scores are right. Only the "same skill twice" check on the profile page could miss such a pair.

## Phase 7 details
- [x] Free: Groq free tier (`openai/gpt-oss-120b`), 2 calls per round, about 3–4k tokens per email
- [x] Facts chosen by code, not the LLM: name, studies, top 3 matched skills (required first), the best project and job for this post, and whether a resume is attached. This list plus the job post is all the email may say
- [x] Two LLM stages: write, then polish for natural flow (told not to add facts); the polished version is used unless it breaks a rule, then the first draft
- [x] Checks in code (`app/domain/email_rules.py`): 60–120 words (greeting + message + sign-off, signature not counted), subject ≤ 9 words, banned phrases (fuzzy, so rewordings are caught), no placeholders, fact check (every tech word, name, number, degree/field and multi-word skill must appear in the facts or the post)
- [x] Failed check → written again with the problems listed, max 3 rounds; still failing → best draft kept with the failed checks shown in red
- [x] Banned list: a standard list of 32 cliché phrases (the 5 phrases from the original brief were not available); edit `BANNED_PHRASES` in `app/domain/email_rules.py` to change it
- [x] 3 styles: natural, direct, technical; "Write again" in another style keeps the last 5 versions in the draft's history
- [x] Drafts only: create / edit / regenerate / delete; your edits are re-checked by the same rules and marked "Edited by you". Nothing is sent (Phase 8); only drafts can be changed
- [x] Signature (name, phone, email, links) added from your profile; needs your full name (409 with a clear message), and the job must be analyzed first
- [x] Education taken from the resume when the profile has none; resume to attach chosen per draft (default resume first)
- [x] Deleting a job deletes its unsent drafts; a sent email blocks the delete (409)
- [x] Logs hold only metadata (model, tokens, rounds), never email text (checked in Docker logs)
- [x] Cold Email page: job (with recruiter email prefilled), resume, style → draft editor with live word count, checks, facts used, attachment; "Write email" link on each saved job
- [x] Live batch (`python -u -m tests.fixtures.email_batch` from `backend/`): 17 of 20 posts done before the free daily token quota ran out; 17/17 passed every rule, 16 on the first round. Not yet run: ai_engineer, cloud_support, game_dev. The script now saves after every post and resumes, and stops cleanly when the quota is used up
- [x] Live Docker: draft written in 1 round (110 words, all checks OK); an edit adding "Kubernetes" was flagged; job delete removed its drafts (temp user deleted)
- Note: the live check found a made-up "computer science student" (resume said ECE) and a project number credited to a job; both are now caught by the fact check (degree/field phrases) and the prompt keeps each detail with its own item.
- Note: the free tier allows about 20 emails a day of batch testing; normal use (a few drafts) is well inside it.

## Phase 8 details
- [x] Google OAuth with PKCE (S256), `access_type=offline`, `prompt=consent`; scopes `gmail.send` + `openid email` only (the app cannot read your mailbox)
- [x] `state` is a random nonce; the PKCE verifier and your user id ride in a signed, 10-minute, httpOnly cookie, so a callback only works in the browser session that started it (forged state, missing cookie, another user's cookie and logged-out callbacks all refused)
- [x] Tokens stored only as Fernet ciphertext (`app/core/crypto.py`); refreshed 2 minutes before expiry; if Google refuses the refresh, the tokens are dropped and the UI says "connect again"
- [x] Unticked "send email" permission on Google's screen → refused, and the half grant is revoked
- [x] Disconnect revokes at Google and deletes the tokens (still deleted if Google cannot be reached; the UI says how to remove it by hand)
- [x] Google calls over plain HTTPS with httpx (`app/integrations/google.py`), no Google SDK; tests mock them with respx
- [x] `POST /emails/drafts/{id}/approve-and-send` needs an `Idempotency-Key` (new per click): the same key never sends twice; the draft row is locked; one cold email per (job, recipient) by the partial unique index
- [x] Before sending: Gmail connected, every check passes again, no unsaved changes (UI), the attached resume still exists with the same SHA-256
- [x] Message: plain text (no HTML, no tracking), our own Message-ID saved before sending (for follow-up threading), the resume PDF attached, header injection refused
- [x] Results: Gmail id → `sent` + application `email_sent` (with event); 4xx or no connection → `failed` (nothing went out; edit and send again); timeout after the request left, 5xx or a crash → `needs_check`, never retried by itself; you look in Gmail Sent and answer "it is there" / "it is not there"
- [x] A `sending` row older than 5 minutes (app stopped mid-send) becomes `needs_check`
- [x] Logs: status, timing and ids only; checked that no token, address or email text is logged (test + Docker logs)
- [x] UI: Settings page (connect / connect again / disconnect, clear errors after Google), "Approve and send" with a confirm step in the draft editor, Email History page (filters, "needs attention", resolve unclear sends)
- [x] `docs/SETUP_GOOGLE.md`: Google Cloud setup step by step, plus fixes for common errors
- [x] Live: real Google accepted the client id and redirect URI (consent URL → Google sign-in, no `redirect_uri_mismatch`); forged and logged-out callbacks refused through Docker (temp user deleted)
- [x] Real send (2026-12-11): Gmail connected, one draft (97 words) sent to your own address in about 2 s; Gmail message and thread id saved, resume attached, application `APP-000002` → `email_sent` with `created` + `email_sent` events; logs held only status and timing
- Note: the Google Cloud app was first in "Testing" without you as a test user (Google: 403 access_denied); fixed in the Google console. See docs/SETUP_GOOGLE.md
- Note: sending runs inside the request (about 1 s), not in the Celery queue as first planned; the result is shown straight away. The crash-safety rules above still apply.
- Note: "It is in my Sent folder" after an unclear send marks the email sent on your word (recorded as a user event), because Gmail gave no message id then. Same idea as a website submission you confirm yourself.
- Note (PLAN R6): whether Gmail keeps our Message-ID is checked at the real send: open the sent email → "Show original" and compare with the id in the database. Follow-ups (Phase 11) also use `threadId`, so threading works either way.
- Note: use `http://localhost:5173`, not `127.0.0.1`, when connecting: the login cookie must match the redirect address.

## Phase 10 details
- [x] Columns (your choice 2026-12-11: rebuilt from the app's data, since the original spec's list is not in the repo): S.No, Date Applied, Company Name, Job Title, Job Type, Location, Application Method, Job Link, Recruiter Name, Recruiter Email, Resume Used, Match Score, Email Sent, Application Submitted, Status, then **your** columns Outcome, Recruiter Response, Interview Date, Assessment Details, Notes. Change them in `COLUMNS` in `app/domain/excel_book.py`
- [x] Only applications that really went out (Gmail-accepted email or confirmed submission); S.No and order by date applied; Status = your outcome if set, else progress (same rule as the dashboard)
- [x] Workbook: frozen header, filter, widths, date format, clickable job links, Outcome dropdown, Interview Date check, a colour per outcome, your columns in green; hidden `App ID` column, hidden `_meta` sheet, very hidden `_snapshot` sheet
- [x] Always rebuilt in full from the database; written to a temp file then renamed (atomic); a backup only when the content changed, last 20 kept
- [x] File locked (open in Excel) → run recorded as failed with a plain message, no temp file left, download still works from memory, database untouched
- [x] Download always rebuilds first, so it is never out of date
- [x] Upload: .xlsx only, 5 MB, 5000 rows; rows matched by App ID and columns by header name (sorting, filtering, moving columns and adding your own columns are fine)
- [x] Only your 5 columns are read; edits elsewhere are listed as "not used"; rows without App ID, unknown App IDs (incl. another user's) and duplicate App IDs are reported
- [x] Values checked: outcome from the list (spelling and case forgiving), real dates (YYYY-MM-DD and common day-first forms), length limits
- [x] Three-way check with the snapshot: edited only in Excel → change; edited only in the app → app kept (an old file never undoes newer app edits); edited in both → conflict, you choose "your file" or "the app"
- [x] Preview first, nothing saved until Apply; at Apply, a value changed in the app after the upload is not overwritten; previews expire after 24 h; apply once only; cancel
- [x] Writes go only through `update_outcome` (event `outcome_changed`, source `excel`); export never writes outcome fields (test)
- [x] Excel Job Tracker page: download, rebuild, upload, preview tables (changes, conflicts with a choice, not used), apply/cancel, recent activity
- [x] Migration `76ceed3deec4`: kind, row number, App ID and resolution on `excel_import_changes`
- Note: the plan's §13 test numbers (1, 3, 5, 6, 7, 8) are from the original spec, which is not in the repo; the tests above cover each rule in PLAN §8 instead.
- Note: no Celery job after each change (plan step 1): the file is rebuilt on every download, on "Rebuild now" and after each import. Inside Docker the file lives in the app volume, so download is the way to get it anyway.
