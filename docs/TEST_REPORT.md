# MatchInfluence V3 — Test Report

> **Policy:** Only executed test runs are recorded here. Unexecuted tests are never marked as passed. External-provider live smoke tests requiring unavailable company credentials are explicitly marked `BLOCKED`.

---

## Execution Log

### Run 001 — Toolkit & Audit Verification (2026-12-06)
- **Tested Revision:** `b2c605deceb86490a0eda91fc9634c3a39da0779` (+ `.agents/skills/` and `docs/`)
- **Environment:** Windows 11, Git 2.55.0, Node v24.17.0, Python 3.11.9
- **Results:** Passed: `28` skills validated | Failed: `0` | Skipped: `0`

### Run 002 — Full Backend Hardening, Migration, Frontend Build & Live Health Verification (2026-12-06)
- **Tested Revision:** Working tree for `CP-02` on `production/backend-hardening` (based on `8a42bbb`)
- **Environment:** Windows 11, Python 3.11.9 (`.venv`), local PostgreSQL 16 (`matchinfluence_test_ci` isolated test DB), temporary ChromaDB per test, Node v24.17.0
- **Executed Commands & Outcomes:**
  1. `.\.venv\Scripts\python.exe -m pytest -v`
     - **Passed:** `14` | **Failed:** `0` | **Skipped:** `0` | **Duration:** `12.24s`
     - **Evidence:** `docs/evidence/pytest_backend_run.txt`
     - **Coverage:** Registration, password policy, Argon2id + legacy bcrypt upgrade, email verification (valid/reuse), login, remember-me, logout session revocation, refresh rotation & reuse family revocation, generic password recovery + expiry + reuse + session revocation, server-side reCAPTCHA (rejects `dev_bypass`), rate limiting (429), CSRF (403), security headers, Google OIDC (RS256/nonce/state/PKCE), Microsoft Entra ID OIDC (RS256/tenant/nonce), unauthorized & cross-user isolation, protected `/influencers/ingest`, config env precedence & prod startup fail-fast, embedding validation (rejects zero/NaN/wrong-dim), platform-scoped creator identities, price preservation on refresh, Postgres-to-Chroma outbox failure + reconcile + rebuild, scoring math (budget/reach/missing price/missing YouTube engagement/cosine), empty DB matching, match idempotency, deduplicated analytics, `/campaigns/generate` confirmation guard (422), bounded batch ingestion (disabled by default, stale-first, max-profiles cap), `/health/live`, `/health/ready`.
  2. `alembic downgrade b6ea8ede11c7` && `alembic upgrade head` (against `matchinfluence_test_ci`)
     - **Result:** **PASSED** (`exit code 0`) — verified both fresh-schema upgrade and existing-schema upgrade/downgrade from `b6ea8ede11c7` to `9f4c2a1b8e30`.
  3. `cd frontend-ui && npm run lint` (`oxlint`)
     - **Result:** **PASSED** — `0 warnings, 0 errors` (`10ms`).
  4. `cd frontend-ui && npm run build` (`tsc -b && vite build`)
     - **Result:** **PASSED** (`261ms`, `dist/index.html` + assets generated).
  5. Live Uvicorn Startup & Health/SPA Benchmark (`uvicorn app.main:app --host 127.0.0.1 --port 8765`)
     - **Result:** **PASSED** — Startup `2.49s`, `/health/live` `200` (`7ms`), `/health/ready` `200` (`796ms`, Postgres `ok`, ChromaDB `ok`), SPA `/` `200`.
  6. `docker build`
     - **Result:** **SKIPPED / BLOCKED LOCALLY** — Docker Desktop daemon (`dockerDesktopLinuxEngine`) is not running on the host machine. Must be verified once Docker Desktop is started or via GitHub Actions CI.

### Run 003 — Remote GitHub Actions CI on `CP-02` (`d0f0255`) — 2026-12-06
- **CI Run:** https://github.com/NUTTYX4/MatchInfluence/actions/runs/47556113074
- **Tested Revision:** `d0f025592557078245cc887848f20dec86f77ecd`
- **Environment:** GitHub Actions `ubuntu-latest`, Python 3.11, PostgreSQL 16-alpine, Node 22
- **Results:**
  - `frontend-build`: **PASSED**
  - `backend-tests` dependency installation: **PASSED**
  - `backend-tests` fresh PostgreSQL `alembic upgrade head`: **PASSED**
  - `backend-tests` `pytest -v`: **FAILED** (`ModuleNotFoundError: No module named 'app'` — `pytest` invoked without `python -m pytest` or `pythonpath = .`)
- **Tracked Under:** `EXT-01`

### Run 004 — Local `CP-03` External Review Remediation Suite (2026-12-06)
- **Tested Revision:** `CP-03` working tree on `production/backend-hardening` (based on `d0f0255`)
- **Environment:** Windows 11, Python 3.11.9 (`.venv`), PostgreSQL 16 (`matchinfluence_test_ci`), temporary ChromaDB, Node v24.17.0
- **Executed Commands & Outcomes:**
  1. `.\.venv\Scripts\pytest.exe -v` (direct `pytest` invocation verifying `pythonpath = .`)
     - **Passed:** `21` | **Failed:** `0` | **Skipped:** `0` | **Duration:** `16.59s`
     - **Evidence:** `docs/evidence/pytest_cp03_run.txt` (machine paths redacted)
     - **New Coverage (`tests/test_cp03_remediations.py`):** `EXT-02` reCAPTCHA v3 action/hostname/freshness + `/auth/config`, `EXT-03` 10-case production config validation, `EXT-04` concurrent PostgreSQL `FOR UPDATE` refresh & password-reset atomicity + idle timeout + cleanup, `EXT-05` OIDC disabled 503 + cancellation redirect + unverified Microsoft `preferred_username` + `409` no-silent-link, `EXT-06` bounded LRU rate limiter + `Retry-After` + 1 MB `413` size guard, `EXT-07` `email_outbox` failure tracking + prior token invalidation, `EXT-08` dedicated-connection PostgreSQL advisory lock overlap prevention + retry request counting.
  2. `alembic downgrade b6ea8ede11c7` && `alembic upgrade head` (`b6ea8ede11c7 <-> 9f4c2a1b8e30 <-> a1b2c3d4e5f6`)
     - **Result:** **PASSED** (`exit 0`)
  3. `cd frontend-ui && npm audit fix && npm audit --omit=dev`
     - **Result:** **PASSED** — `0 vulnerabilities` (resolved 2 `react-router` advisories)
  4. `cd frontend-ui && npm run lint && npm run build`
     - **Result:** **PASSED** — `oxlint` 0 warnings/0 errors (`13ms`), `tsc -b && vite build` (`240ms`)

### Run 005 — Remote GitHub Actions Linux CI & Docker Smoke Test on `CP-03` (`2f83a7b`) — 2026-12-06
- **CI Run:** https://github.com/NUTTYX4/MatchInfluence/actions/runs/47617296798
- **Tested Revision:** `2f83a7b253423651c6343ebaae433675a66fbd44`
- **Environment:** GitHub Actions `ubuntu-latest`, Python 3.11, PostgreSQL 16-alpine, Node 22, Docker
- **Results:**
  - `frontend-build` (`npm ci`, `npm run lint`, `npm run build`): **PASSED (`success`)**
  - `backend-tests` (Postgres 16 service with `pg_isready -U postgres -d matchinfluence_test`, CPU PyTorch + pinned requirements, `alembic upgrade head`, `alembic downgrade b6ea8ede11c7`, `alembic upgrade head`, `python -m pytest -v` 21/21): **PASSED (`success`)**
  - `docker-build-and-smoke` (multi-stage CPU-only Linux image build, non-root `uid 10001` verified, LF `scripts/start.sh` verified, in-container Alembic migrations against Postgres 16, `/health/live`, `/health/ready` `"status":"ready"`, SPA `/` HTML, ChromaDB volume write & persistence across `docker restart`, graceful `docker stop`): **PASSED (`success`)**
- **Overall Conclusion:** **`success`** (duration ~4m19s)

### Run 006 — Local `CP-04` Final Backend Verification Suite (2026-12-06)
- **Tested Revision:** `CP-04` working tree on `production/backend-hardening` (based on `e192405`)
- **Environment:** Windows 11, Python 3.11.9 (`.venv`), PostgreSQL 16 (`matchinfluence_test_ci`), temporary ChromaDB, Node v24.17.0
- **Executed Commands & Outcomes:**
  1. `.\.venv\Scripts\pytest.exe -v`
     - **Passed:** `27` | **Failed:** `0` | **Skipped:** `0` | **Duration:** `20.76s`
     - **Evidence:** `docs/evidence/pytest_cp04_run.txt` (machine paths redacted)
     - **New Coverage (`tests/test_cp04_final_verification.py`):** `CP4-01` absolute session-family expiry & throttled idle activity update, `CP4-02` untrusted `X-Forwarded-For` rate-limit protection & chunked streamed body `413`, `CP4-03` mandatory reCAPTCHA v3 fields rejecting malformed responses, `CP4-04` unverified Microsoft user verification -> authenticated login, `CP4-05` recoverable `email_outbox` retry + body scrubbing + HTTPS Email API adapter, `CP4-06` billable provider unit accounting (`103` units).
  2. `cd frontend-ui && npm run lint && npm run build && npm audit --omit=dev`
     - **Result:** **PASSED** (`oxlint` 0 warnings/0 errors, `vite build` `524ms`, `0 vulnerabilities`).

### Run 007 — Remote GitHub Actions Linux CI & Production-Mode Docker Smoke on `CP-04` (`c293b38`) — 2026-12-06
- **CI Run:** https://github.com/NUTTYX4/MatchInfluence/actions/runs/47618175820
- **Tested Revision:** `c293b38a18918d44d4037899cadb63e6c87878d3`
- **Environment:** GitHub Actions `ubuntu-latest`, Python 3.11, PostgreSQL 16-alpine, Node 22, Docker
- **Results:**
  - `frontend-build` (`npm ci`, `npm audit --omit=dev` 0 vulns, `oxlint`, `tsc -b && vite build`): **PASSED (`success`)**
  - `backend-tests` (`pip-audit`, Alembic fresh + downgrade/re-upgrade through `b2c3d4e5f6a7`, `python -m pytest -v` 27/27): **PASSED (`success`)**
  - `docker-build-and-smoke` (clean Linux multi-stage CPU-only image build, non-root `uid 10001`, LF `scripts/start.sh`, **production-mode** startup with synthetic credentials, `/health/live`, `/health/ready`, SPA `/`, `/auth/config`, actual ChromaDB 384-dim vector insertion & retrieval before and after `docker restart`, PostgreSQL `pg_dump`/`psql` backup & restore on disposable data, container stats, graceful `docker stop`): **PASSED (`success`)**
- **Overall Conclusion:** **`success`** (all 3 jobs completed successfully)

### Run 008 — `CP-05` Part A Local Verification & Remote Strict Audit Findings (2026-12-06)
- **Tested Revisions:** `dda30348ab8980af84d75691fdc3dfaf74ce629a` (`production/backend-hardening`) and `5373dc50285d4bc784684289f8fbf9672102ea42` (`production/frontend-experience`)
- **Remote CI Runs:**
  - Backend: https://github.com/NUTTYX4/MatchInfluence/actions/runs/47619526957
  - Frontend: https://github.com/NUTTYX4/MatchInfluence/actions/runs/47619862889
- **Results:**
  - Local `pytest -v`: **PASSED** (`27 passed in 18.75s`, 0 warnings).
  - Headless Chrome Visual Capture (1440×900 & 390×844): **PASSED** — 2 baseline PNGs + 11 concept PNGs saved under `docs/evidence/frontend/`.
  - Remote `frontend-build`: **PASSED (`success`)**.
  - Remote `backend-tests` (`pip-audit` strict gate): **FAILED** — 1 advisory on `sentence-transformers==4.1.0` and 6 advisories on `transformers==4.57.6` (4 no-upstream-fix `chromadb` advisories explicitly waived pending owner approval).
- **Remediation:** Upgraded to `sentence-transformers==6.3.0` and `transformers==5.26.0` in CP-06 Part A (`9740420`).

### Run 009 — Local `CP-06` Part A ML Security Closure, Strict Audit & Real Embedding Benchmark (2026-12-06)
- **Tested Revision:** `9740420be4d7a86b9dec1d6d8dd31d16c268e138` (`production/backend-hardening`)
- **Resolved Dependency Set:** `torch==2.6.0+cpu`, `sentence-transformers==6.3.0`, `transformers==5.26.0`, `huggingface-hub==2.6.0`, `tokenizers==0.23.3`, `chromadb==1.5.9`, `fastapi==0.165.2`, `starlette==1.10.0`, `PyJWT==2.15.1`, `python-dotenv==1.2.4` (full 149-package resolved lock saved in `requirements.lock`).
- **Executed Commands & Outcomes:**
  1. `pip-audit -r requirements.txt --desc off --ignore-vuln PYSEC-2026-311 --ignore-vuln PYSEC-2026-3813 --ignore-vuln PYSEC-2026-3814 --ignore-vuln PYSEC-2026-3815`
     - **Result:** **PASSED (`exit 0`)** — `No known vulnerabilities found, 4 ignored` (0 vulnerabilities in `sentence-transformers==6.3.0`, `transformers==5.26.0`, `torch==2.6.0+cpu`, `PyJWT==2.15.1`, `starlette==1.10.0`, `fastapi==0.165.2`).
  2. `pytest -v` (isolated PostgreSQL 16 `matchinfluence_test_ci`)
     - **Passed:** `27` | **Failed:** `0` | **Skipped:** `0` | **Duration:** `17.89s`
  3. Real CPU ML Workload (`all-MiniLM-L6-v2` real model load, 384-dim embedding generation, ChromaDB `PersistentClient` upsert, cosine similarity query & top-match assertion):
     - **Result:** **PASSED (`exit 0`)** — `top_match = creator-tech` (`cosine_dist = 0.2908`, 384-dim validated).
     - **Cold Model Load + First Embedding:** `6746.8 ms` (`6.75 s`)
     - **Warm Embedding Latency (avg):** `8.0 ms`
     - **End-to-End Query Embed + ChromaDB Match Latency:** `11.7 ms`
     - **Memory Footprint (Windows Working Set RSS):** Base `67.7 MB` -> Post-Load `512.1 MB` -> Peak `512.1 MB` (delta `+444.4 MB`).

### Run 010 — Remote GitHub Actions Linux CI on `CP-06` Part A (`9740420`) & Frontend 5-Viewport Verification (2026-12-06)
- **Backend Remote CI Run:** https://github.com/NUTTYX4/MatchInfluence/actions/runs/47620973797 (`production/backend-hardening` @ `9740420be4d7a86b9dec1d6d8dd31d16c268e138`)
  - `backend-tests` (strict `pip-audit` + Alembic fresh/downgrade/upgrade + `pytest -v` 27/27): **PASSED (`success`)**
  - `frontend-build` (`npm ci`, `npm audit --omit=dev`, `oxlint`, `tsc -b && vite build`): **PASSED (`success`)**
  - `docker-build-and-smoke` (multi-stage CPU-only production Docker image, ChromaDB persistence, Postgres backup/restore): **PASSED (`success`)**
- **Frontend Multi-Viewport & Interactive Verification (Headless Chrome CDP on `production/frontend-experience`):**
  - **Viewports Tested:** `320px`, `390px`, `768px`, `1024px`, `1440px`
  - **Scope:** `concept-1-editorial-ledger.html`, `concept-2-graphite-instrument.html`, `concept-3-nordic-studio.html`, and all 6 primary views of `editorial-ledger-refined.html` (`discovery`, `brief`, `history`, `analytics`, `settings`, `auth`).
  - **Overflow Assertions (`scrollWidth <= innerWidth`):** **45 / 45 PASSED (`0` failures)**
  - **Interactive Assertions:** Mobile slide-over drawer open/close (`sidebarOpen: true`), platform filter (`YouTube` -> `3` rows), Table-to-Grid layout switch (`3` cards) — **PASSED**
  - **Visual Evidence:** `15` refined PNGs saved under `docs/evidence/frontend/refined-editorial/` + `3` updated mobile PNGs under `docs/evidence/frontend/concepts/` (visually inspected).

### Run 011 — `CP-07` Serene Logic: Lavender Glass Full-Stack E2E, 6-Viewport Responsive & Regression Suite (2026-12-06)
- **Tested Branch:** `production/frontend-experience`
- **Executed Commands & Outcomes:**
  1. `cd frontend-ui && npm run lint` (`oxlint`): **PASSED** — `0 warnings, 0 errors` (`11ms`).
  2. `cd frontend-ui && npm run build` (`tsc -b && vite build`): **PASSED** (`230ms`) — `index.js`: `309.37 kB` (`92.25 kB` gzipped), `index.css`: `33.46 kB` (`6.48 kB` gzipped), lazy `Analytics.js`: `381.16 kB` (`109.71 kB` gzipped).
  3. `cd frontend-ui && npm audit --omit=dev`: **PASSED** — `0 vulnerabilities`.
  4. `.\.venv\Scripts\pytest.exe -v` (isolated PostgreSQL 16 `matchinfluence_test_ci`): **PASSED** — `27 passed, 0 failed` (`19.70s`).
  5. Full-Stack Isolated Headless Chrome CDP E2E (live FastAPI `uvicorn` serving `frontend-ui/dist`, isolated PostgreSQL 16 + temporary ChromaDB seeded with 3 real MiniLM-embedded YouTube/Instagram creators):
     - **6-Viewport Overflow Matrix (`320×568`, `390×844`, `768×1024`, `1024×768`, `1440×900`, `1920×1080` × 6 screens):** **36 / 36 PASSED (`0` failures)**
     - **Initial Page Load Performance:** `DOMContentLoaded = 302 ms`, `Load = 303 ms`
     - **Functional E2E Assertions:** Registration & cookie login (`true`), session restoration across reload (`true`), real campaign brief creation & confirmation (`true`), real `/match` returning `3` YouTube/Instagram creators with `TikTok` absent (`hasTikTok: false`) and explicit `Pricing unavailable` (`true`), Table → Grid toggle (`3` cards), floating glass Detail Drawer open (`true`) + mobile 390px bottom sheet + Escape-to-close (`true`), Campaign History (`1` row), Analytics estimated metrics (`true`), Settings Reduced Motion (`data-motion="reduced"`) & Solid Glass (`data-transparency="reduced"`), Command Palette open (`true`), and real Logout redirect to Auth (`true`).
     - **Visual Evidence:** `14` desktop & mobile PNGs saved and inspected under `docs/evidence/frontend/lavender-glass/`.

---

## External Provider Live Verification Matrix (Company Credentials Required)

| Integration | Automated Local Mocked Test | Live Production Smoke Test | Reason |
| :--- | :---: | :---: | :--- |
| Google OIDC | **PASSED** (`test_auth_security.py`) | `BLOCKED` | Requires company Google OAuth credentials |
| Microsoft Entra ID OIDC | **PASSED** (`test_auth_security.py`) | `BLOCKED` | Requires company Entra ID app registration |
| Transactional Email (SMTP) | **PASSED** (`test_auth_security.py`) | `BLOCKED` | Requires company SMTP & verified sender domain |
| Google reCAPTCHA | **PASSED** (`test_auth_security.py`) | `BLOCKED` | Requires company reCAPTCHA site/secret keys |
| LLM Provider / Gemini | **PASSED** (resilience/fallback) | `BLOCKED` | Requires company-approved API keys & budget |
| YouTube Data API / Apify | **PASSED** (bounded job caps) | `BLOCKED` | Requires company-approved API keys & spending limits |


### Run 012 - CP-08 Liquid Glass Optical and Motion Refinement (2026-12-06)
- **Branch:** `production/frontend-experience` (starting checkpoint `44304a2`).
- **Commands and outcomes:**
  1. `npm run lint` (`oxlint`): 0 warnings, 0 errors.
  2. `npm run build`: passed; main JS 319.39 kB (95.33 kB gzip), CSS 46.01 kB (8.58 kB gzip), lazy Analytics 381.16 kB (109.71 kB gzip).
  3. `npm audit --omit=dev`: 0 vulnerabilities.
  4. `pytest -q`: 27 passed (17.61 s).
  5. `node scripts/verify_liquid_glass_cp08.mjs` (Playwright, installed Chrome, live FastAPI + PostgreSQL + ChromaDB + real MiniLM): **36/36 viewport overflow checks passed** (320x568, 390x844, 768x1024, 1024x768, 1440x900, 1920x1080), **0 console errors**.
     - Defects found and fixed during the run: 4 px overflow on auth at 1024 (ambient orb negative offset), faint heading bleed behind the command palette, a redundant `/auth/refresh` call without a CSRF cookie on cold boot.
     - Scenario assertions: lens valid after rapid direction reversal (true); nav lens active (true); TikTok absent (true); drawer focus trap (true), `closing` class mid-exit (true), unmounted after exit (true); palette closes cleanly (true); mobile 390x844 search top 412 px and table top 692 px; Glass/Solid and Fluid/Reduced datasets applied.
- **Measured rendering (headless Chrome with video recording on, per-scenario `requestAnimationFrame` deltas):** average frame interval 7.37-8.78 ms, CLS 0.0003-0.0016, 2-6 frames over 34 ms per scenario. Headless is not vsync-capped, so these figures are **not** a 60 FPS claim; no Chrome trace file was captured.
- **Not verified:** Firefox and WebKit (not installed), composited text contrast ratios (not measured), that SVG `feDisplacementMap` backdrop refraction visibly renders (progressively enabled on Chromium; screenshots show translucency and rims, but displacement was not isolated), true shared-element morph (the card-to-detail change uses the View Transition API as a root crossfade), Docker CI (pending push).
- **Evidence:** `docs/evidence/frontend/liquid-glass-refinement/` (7 `.webm`, begin/mid/settled PNGs, `cp08-verification-metrics.json`).

## Run 013 · CP-09A · 2026-12-06

Windows local virtualenv, baseline 5dacfe3. A one-shot HTTPX probe checked the GitHub Models catalog, Gemini configured model metadata, YouTube channels.list, Apify account and actor metadata, Resend domain list, and both OIDC metadata endpoints. A read-only PostgreSQL query and HTTP GETs to both FastAPI health endpoints passed. No automated application suite was run in this checkpoint. [Sanitized results](PROVIDER_VERIFICATION.md)

## Run 014 · CP-09B · 2026-12-06

Windows, Chrome and Vite; based on CP-09A `2187f07`. `node scripts/verify_cp09_sidebar.mjs` reproduced three active indicators and zero intermediate route frames before the patch. After the patch, expanded, collapsed and mobile sidebar alignment, keyboard focus and Escape passed. The route transition recorded seven intermediate frames. Settings passed six viewport checks, reduced-motion and solid-material switching. No uncaught page errors. `npm run lint` and `npm run build` passed. [Fixture screenshots and video](evidence/frontend/cp09-polish/)

## Run 015 · CP-09C local startup · 2026-12-06

Windows development settings, based on CP-09B `9a9265b`. `scripts/start-local.ps1 -CheckOnly` and `-Vite -CheckOnly` passed PostgreSQL/Alembic checks. `scripts/start-local.ps1 -Port 8011` built and served the frontend with HTTP 200 for `/`, `/health/live` and `/health/ready`. This smoke used temporary Chroma storage, and PostgreSQL preflight was read-only.

`python -m pytest -q tests --tb=no` against disposable local PostgreSQL initially reported 19 passes and 8 failures because the live dotenv verification requirement and Microsoft tenant allowlist leaked into tests. After isolating fixture configuration and adding outbox assertions, all 27 passed in 17.54 s. The verification-body assertion failed before the protection was added. npm production audit reported zero findings. Pinned Python audit returned zero unwaived findings among packages it checked, four documented ChromaDB exceptions, and a skipped `torch==2.6.0+cpu` build. Docker daemon check failed because its named pipe did not exist.

CP-08 Chromium regression passed on rerun with public font access: 36/36 viewport checks, zero console errors and all scenario assertions expected by the suite. The restricted run recorded seven network-denied resource errors. [Sanitized fixture metrics](evidence/local-acceptance/cp08-regression.json)

## Runs 016–017 · CP-09 local gates · 2026-12-06

Windows Docker Desktop Linux engine 29.9.3. `docker --context desktop-linux build --progress quiet -t matchinfluence:cp09-local .` passed on the final source tree based on `843a24e`. Local image digest `sha256:368fc471a19ab74a5c26bee1f2a0adfea9ed95425a3be4d56836d22f99c8522f`. Production smoke ran on an internal network with disposable PostgreSQL and synthetic settings. Alembic on a fresh schema, UID 10001, HTTP live/ready responses, SPA root, CAPTCHA config response and graceful shutdown passed. The app-only container snapshot was 0.13% CPU and 98.25 MiB RAM at idle. Readiness and stats collection took 4.5 s together. These are local smoke observations.

Latest Chrome sidebar checks passed after removing the collapse timer that could interrupt the lens. Two repetitions observed 23 and 22 intermediate frames. The recorded repetition observed 18. Final lint and TypeScript/Vite build passed.

Live email resend returned app HTTP 200 and provider HTTP 403. One outbox attempt, failed status, body absent. Live delivery failed. [Provider report](PROVIDER_VERIFICATION.md)

## CP-09C Gmail acceptance · 2026-12-06

The restarted localhost backend passed liveness, PostgreSQL and ChromaDB readiness, and the verification and reset routes returned HTTP 200. The read-only PostgreSQL startup preflight confirmed Alembic head. Gmail SMTP passed validated STARTTLS and authentication. One verification email and one recovery email were accepted in one attempt each. Both outbox rows lacked a message body, and both issued tokens were hashed and matched configured lifetimes. The owner confirmed receipt and completed verification, corroborated by a read-only database check. Anonymous profile returned 401. Recovery completion and authenticated browser checks await owner action.

The owner completed the live local password recovery and signed in with Remember Me. A read-only database check confirmed both events. python -m pytest -q tests --tb=no passed 27/27 in 20.92 seconds against the separate disposable local PostgreSQL database.

Google and Microsoft OAuth start endpoints returned 302 to the official HTTPS authorities with exact localhost callbacks, S256 PKCE, state and nonce. Consent and provider callbacks remain unverified.

## CP-10A · 2026-12-06

Recovered the reviewed baseline. The running OpenAPI document contains 26 operations. Recorded safe status probes, creator inventory and provider metadata under `docs/evidence/cp10-local-acceptance/`. The isolated PostgreSQL fixture regression passed 27/27 in 20.00 s. The live database was inspected read-only and had 221 creators. See the separate interactive session evidence.

Live CP-10A Chrome session suite passed: verified login, Remember Me, reload and protected Settings, missing-CSRF rejection, refresh rotation, logout, anonymous rejection, one invalid-password 401, and second login. Authenticated campaigns and creator paging returned 200; invalid query values returned 422. See docs/evidence/cp10-local-acceptance/session.json. Reproduce with node scripts/verify_cp10_session.mjs and interactively enter the QA credentials.

## CP-10 follow-up · 2026-12-06

CP-10A follow-up. Private backup restore catalogue and Chroma integrity checks passed. After additive repair, 221 creator IDs and all 15 previous vector IDs were present. Five offline read-only topic probes returned 25 joinable creator candidates each. A direct Gemini 3.5 Flash-Lite probe used one owner-approved request on a Free tier project with billing disabled. HTTP 200 and JSON output passed. Missing budget, reach and currency were preserved. Audience was inferred rather than omitted. No app inference request was sent.

CP-10 first form correction. `node scripts/verify_cp10_brief.mjs` first failed on the prefilled budget and passed after the correction. `npm run lint` and `npm run build` passed. [Sanitized CP-10 evidence](evidence/cp10-local-acceptance/)

CP-09 sidebar regression passed after the repair and fixture rerun: expanded, collapsed and mobile alignment, active-route lens, and six settings viewport checks. CP-10 brief fixture also verified two rapid submit events resulted in one request.

## CP-10 local application checkpoint

- Isolated PostgreSQL backend suite passed 32 tests in 19.93 seconds. Includes Gemini response validation, edit ownership, CSRF, campaign revision and currency comparability. The migration downgraded and re-upgraded in the disposable database before the additive upgrade on the populated local store.
- Frontend lint and TypeScript/production build passed. CP-08 isolated Chrome checks passed across seven motion/control scenarios, with no recorded JavaScript errors. CP-09 sidebar and CP-10 incomplete-brief fixtures passed.
- The initial five-campaign Chrome suite completed five successful Gemini-backed customer journeys and verified 18 populated viewport checks. OpenAPI now lists 28 operations; anonymous requests to both new saved-campaign endpoints returned 401.
- Production Docker image built successfully. Fresh isolated PostgreSQL migrations, non-root UID 10001, liveness, readiness, SPA and auth configuration passed. The populated database was separate.
- The production npm audit found zero vulnerabilities. The locked Python audit found no known vulnerabilities with four existing ChromaDB exceptions excluded, and excluded the locally supplied PyTorch CPU wheel from coverage.
- Final live recheck passed all five saved edits, rematches, analytics coverage, run history and CSV comparisons. Discovery search/reset, Table/Grid, mobile creator details, and 18 populated viewport checks passed. The temporary 320 px chart overflow was reproduced and fixed. The subsequent read-only pass verified both chart surfaces for all five saved campaigns using the final chart-sizing fix. Zero additional Gemini calls.
- Remaining limits include Firefox, WebKit, composited contrast, a full live walk of every visible control and catalogue relevance. Google consent remains unverified and Microsoft OAuth is deferred.

[Five-campaign results](CP10_CAMPAIGN_ACCEPTANCE.md) ? [Endpoint results](CP10_ENDPOINT_MATRIX.md)

## CP-11 matching and metric checkpoint

CP-10 remote [run 47647158420](https://github.com/NUTTYX4/MatchInfluence/actions/runs/47647158420) passed. CP-11 passed 40 isolated backend tests, including engagement, currency, confirmed-query, relevance and ownership regressions. The disposable downgrade/re-upgrade passed. A verified backup preceded the additive local upgrade. [Benchmark](CP11_MATCHING_EVALUATION.md)

## CP-11 browser and release checkpoint

CP-11 Chrome passed 20 isolated control groups, 12 latest discovery/analytics viewport checks and zero JavaScript exceptions. CP-08 passed 36 viewport checks with no JavaScript errors. CP-09 sidebar, CP-10 brief fixture, frontend lint, TypeScript and build passed. Final Docker image and smoke passed with an isolated PostgreSQL instance and non-root UID 10001. npm production audit reported zero vulnerabilities. The Python pinned audit reported no known vulnerabilities with four existing ChromaDB exclusions and the local PyTorch CPU wheel excluded. Two interactive QA sign-in windows timed out. [Evidence](evidence/cp11/controls-isolated.json)


### Run 013 — V2 Offline Matching & Isolated `pgvector` Benchmarks (`2026-12-06`)
- **Scripts:** `scripts/benchmark_matching_v2.py`, `scripts/benchmark_pgvector_v2.py`
- **Evidence:** `docs/evidence/v2/matching.json`, `docs/evidence/v2/pgvector.json`
- **Matching Benchmark (`104` labeled synthetic profiles, `5` dev + `5` held-out briefs, CPU `2` threads):**
  - `model_load_ms`: `225.08 ms`, `corpus_embed_ms`: `313.21 ms`, `query_p95_ms`: `11.957 ms`, `cross_encoder_load_ms`: `99.14 ms`, `process_peak_rss_mib`: `609.40 MiB`.
  - Held-out `NDCG@10` / `Avg Irrelevant`: `dense` (`0.892` / `5.2`), `cp11_qualification_proxy` (`0.792` / `1.4`), `rrf_cross_encoder_12` (`0.785` / `6.2`), `rrf_qualified_mmr` (`0.743` / `1.4`), `rrf_qualified` (`0.718` / `1.4`).
- **Vector Store Benchmark (Docker `pgvector/pgvector` PG 16.12 + `pgvector 0.8.1`, `1 vCPU`, `512 MiB` RAM):**
  - `500` rows: `pgvector` exact p95 `0.199 ms` (`100%` recall), HNSW p95 `0.340 ms` (`100%` recall), container memory `70.26 MiB`.
  - `5,000` rows: `pgvector` exact p95 `1.352 ms` (`100%` recall), HNSW p95 `1.016 ms` (`69.7%` recall), container memory `142 MiB`; custom `pg_dump`/`pg_restore` verified with `5,000` vectors + HNSW index + MD5 parity.

## V2 Foundations Verification Run (`CP-11C`, `CP-14A`, `CP-14B`, `CP-12A`, `CP-13A`) · 2026-12-06

1. **Backend Test Suite (`.\.venv\Scripts\pytest.exe -v`):** **`46 / 46` PASSED** (`22.47s`, isolated `matchinfluence_test_ci` PostgreSQL 16 DB).
2. **Alembic Migration Round-Trip:** `alembic downgrade b6ea8ede11c7` -> `alembic upgrade head` (`e5f6a7b8c9d0`) **PASSED**.
3. **Strict Python Security Audit (`pip-audit`):** `No known vulnerabilities found, 4 ignored` (only the 4 documented no-upstream-fix `chromadb` waivers). **PASSED**.
4. **Frontend Checks (`frontend-ui`):** `oxlint` (`0` warnings, `0` errors), `tsc -b && vite build` (`522ms`), `npm audit --omit=dev` (`0` vulnerabilities). **PASSED**.
5. **CP-11C Matching Benchmark (`scripts/benchmark_matching_v2.py` -> `docs/evidence/v2/matching.json`):** `132` profiles, `10` unseen paraphrased briefs; `B_dense_qualified` `NDCG@10=0.594`, `A_cp11_production` `0.586`, weighted RRF `0.556–0.557`; shortlist optimizer exact brute-force parity at `N=10`, `0.494 ms` at `N=50`.
6. **CP-14A Linux Docker ONNX Benchmark (`scripts/benchmark_onnx_v2.py` -> `docs/evidence/v2/onnx_benchmark.json`):** Isolated `--cpus=1 --memory=512m` containers; PyTorch FP32 `478.45 MiB` peak (`7,180.29 ms` cold start), ONNX FP32 `251.24 MiB` peak (`165.06 ms` cold start, `1.000000` parity — **PASS**), ONNX INT8 `147.18 MiB` peak (`0.968677` Pearson `r` — **FAIL < 0.98 gate**).
7. **CP-14B Isolated `pgvector` Prototype (`scripts/verify_pgvector_prototype.py` -> `docs/evidence/v2/pgvector_prototype.json`):** Disposable `pgvector/pgvector:0.8.1-pg16`; `100%` pass on rollback, FK cascade zero-orphans, `tsvector` FTS, `8x` concurrency (`143.33 ms`), `pg_dump`/`pg_restore` MD5 parity (`8b21ec6f2eb681e12af337356ab9d5f1`), migration rollback, and `18/18` (`1.0000`) exact top-K shadow parity vs. ChromaDB.

## V2 Integration & SaaS Expansion Verification (`CP-14C`, `CP-14D`, `CP-11D`, `CP-12B`, `CP-13B`) · 2026-12-06

1. **Backend Test Suite (`.\.venv\Scripts\pytest.exe -v`):** **`51 / 51` PASSED** (`32.12s`, including `tests/test_v2_integration.py`).
2. **Alembic Migration Round-Trip (`matchinfluence_test_ci`):** `f6a7b8c9d0e1 -> b6ea8ede11c7 -> f6a7b8c9d0e1` **PASSED**.
3. **Zero-Waiver Security Audit on Lightweight Candidate (`pip-audit -r requirements-lightweight.txt --desc off`):** **`No known vulnerabilities found`** (`0` findings, `0` waivers).
4. **Frontend Checks (`frontend-ui`):** `oxlint` (`0` warnings, `0` errors), `tsc -b && vite build` (`432ms`), `npm audit --omit=dev` (`0` vulnerabilities).
5. **Full Lightweight FastAPI + ONNX FP32 + `pgvector` Docker Benchmark (`scripts/verify_lightweight_app_v2.py` -> `docs/evidence/v2/lightweight_app_benchmark.json`):**
   - Image: `1,072.26 MiB` (`-55.21%` vs legacy `2,393.90 MiB`), `torch=false`, `sentence_transformers=false`, `transformers=false`, `chromadb=false`.
   - Memory (`--cpus=1 --memory=512m`): startup `73.36 MiB`, idle `73.20 MiB`, peak during cold/warm/4x concurrent `/match` **`281.07 MiB`** (`PASS <= 300 MiB & < 512 MiB`).
   - Latency: cold readiness `2,481.26 ms`, cold `/match` `483.81 ms`, warm `/match` `42.25 ms` p50 / `47.53 ms` p95, 4x concurrent `161.17 ms` total, restart ready `1,360.29 ms` with shortlist persistence.
   - Staging 221-creator parity: `221/221` embedded (`0` orphans), `1.0000` canonical top-10 parity vs ChromaDB, `pg_dump`/`pg_restore` MD5 parity `4e8f89600eabded65428a649ec116320`.
6. **6-Viewport Headless Chromium Browser E2E (`node scripts/verify_v2_workflows_browser.mjs` -> `docs/evidence/v2/browser_workflows.json`):**
   - Shortlist reload persistence, explicit note clearing, feedback submission, side-by-side comparison sheet, Analytics data coverage, and **`12 / 12` viewport checks (`0 px` overflow)** across `320×568`–`1920×1080`, **`0` console errors**, **`0` page errors**.

## CP-15 Release Engineering & Scale Verification · 2026-12-06

1. **Repository Hygiene (`engineering/validation/repo_hygiene.py`):** `REPO_HYGIENE_OK (0 violations)`.
2. **Backend Regression (`pytest -q`):** `51/51` passed (`29.31s`).
3. **Synthetic Scale Benchmark (`engineering/benchmarks/benchmark_scale_and_failures_v2.py` -> `docs/evidence/v2/scale_and_failure_benchmark.json`):**
   - `N=50..5000` on disposable `pgvector/pgvector:0.8.1-pg16` (`1 vCPU`, `512 MiB`): dense p95 `0.835 ms` (`N=50`) -> `1.130 ms` (`N=500`) -> `3.953 ms` (`N=5,000`); FTS p95 `0.678–1.925 ms`; `5,000`-row `pg_dump`/`pg_restore` verified.
   - Controlled failures (`7/7` passed): DB unavailable, wrong-dim/NaN/zero embeddings, fail-closed unknown provider, quota exhaustion, optimizer duplicate & irregular-budget scaling.

## Render 0.1 CPU & Supabase Compatibility Verification · 2026-12-06

1. **Backend Test Suite (`pytest -q`):** `52/52` passed (including `test_supabase_asyncpg_connect_args_and_render_https_email_validation`).
2. **Render Free `0.1 CPU / 512 MB` vs. `1.0 CPU / 512 MB` Benchmark (`docs/evidence/v2/render_cpu_benchmark.json`):** Verified `extensions.vector` schema, `statement_cache_size=0`, bounded pool (`2+2`), separate migration + least-privilege runtime roles, shortlist persistence, and cross-user isolation across `50, 100, 250, 500` synthetic creators.

## CP-15 Free-tier staging gate · 2026-12-06

- **Reviewed baseline CI:** [run 47673871275](https://github.com/NUTTYX4/MatchInfluence/actions/runs/47673871275) completed successfully at `0d40d3761b7166a09e082d8b8d681bd1ce46dc85`. `backend-tests`, `frontend-build`, `lightweight-onnx-pgvector` and `docker-build-and-smoke` each passed.
- **Development regression:** `python -m pytest -q` passed 53 tests. `npm run lint`, `npm run build` and `npm audit --omit=dev` passed with zero production vulnerabilities reported. A real temporary PostgreSQL TLS probe accepted the configured CA and hostname and rejected a wrong hostname and unknown CA. The staging image required Basic access before the SPA and API, then still required account authentication. Its launch script refused startup migrations and more than one worker in staging.
- **Focused command:** `python engineering/benchmarks/benchmark_render_cpu_v2.py --image matchinfluence-lightweight:staging-gate`. A baked image with an offline-precomputed synthetic catalogue ran at 0.1 CPU / 512 MiB with verified model checksum and two database connections. The PostgreSQL database was disposable and used Supabase-style schemas and separate roles on an isolated Docker network. [Evidence](evidence/v2/render_cpu_benchmark.json)
- **Memory:** Historical `0d40d37` 0.1 CPU peak was `512.00 MiB`. The follow-up diagnostic with cold model file pages measured `358.34 MiB` and about `86 MiB` retained file cache. After releasing those pages on model load, peak was **319.65 MiB** and post-restart peak **318.71 MiB**, with zero OOM events. At burst completion, cgroup usage was `214.57 MiB`, of which `208.65 MiB` was anonymous and `0.00 MiB` file cache. Process RSS was `261.14 MiB` with a `324.15 MiB` high-water mark. These are separate measurements of cgroup-charged and process-resident memory.
- **Latency and SQL:** `15.17 s` readiness, `7.39 s` first match and `11.99 s` restart readiness after Docker restart returned. Warm fresh p95 `382.22/410.34 ms`; unchanged p95 `158.65/134.03 ms` at `50/500` (4 fresh and 3 repeated samples per size). Four distinct concurrent matches plus authentication completed in `4.40 s`. The 0.1 CPU cgroup throttled in `421/433` periods. `pg_stat_statements` recorded `10` calls per unchanged run at both sizes after batching, down from `14/19` in the cold-file-cache diagnostic. Counts include transaction and driver traffic. Historical matching exercised a different workload with random fixture vectors and a Windows source bind mount, so its latency is contextual.
- **Matching and persistence:** `5/5` and `10/10` ranked results at `50/500` were relevant synthetic technology creators on the required YouTube platform. Replacing the catalogue changed result IDs for a cached brief. The edit incremented the campaign revision, cross-user access returned 404, and the shortlist survived restart. Hosted security, wake, allowances and full cloud workflows are pending.
- **Numerical parity:** In the baked image with networking disabled, the checksum-verified FP32 model produced identical vectors on 10 synthetic inputs with the default arena and the tuned arena setting. Maximum absolute component difference was `0`.
- **Candidate CI:** [Run 47677238547](https://github.com/NUTTYX4/MatchInfluence/actions/runs/47677238547) completed successfully at `6e4353580f95d461c75ecc25aefc3a3f6c06aa91`. `frontend-build`, `backend-tests`, `lightweight-onnx-pgvector` and `docker-build-and-smoke` passed.

## CP-15 MCP staging preparation · 2026-12-06

- **Hosted inspection:** Render returned one selected workspace with no services or Blueprints before planning. Supabase returned PostgreSQL 17.12, zero public base tables and pgvector 0.8.2 available without an installed version. The MCP SQL role reported `transaction_read_only=on` and no database `CREATE` permission. The `postgres` role has database and `extensions` create privileges, while pgvector reports `trusted=false`. Extension installation still requires the authorized managed project path. TLS reported by that SQL connection covers the MCP backend connection only.
- **Disposable compatibility:** Ran candidate-image `python -m alembic upgrade head` and `python -m alembic current` against PostgreSQL 17.10 with pgvector 0.8.2 in `extensions`. Revision `f6a7b8c9d0e1` reached head. Verified 18 public tables, `extensions.vector(384)`, two vector-table constraints and four indexes. Hosted migration and app-to-database TLS are unverified.
- **Release preparation:** GitHub confirmed the release fast-forward to exact SHA `6e4353580f95d461c75ecc25aefc3a3f6c06aa91`. Render returned a first-sync plan at the same SHA. The first sync requires approval and the planned service has no deployed URL yet. [Render plan](https://dashboard.render.com/blueprint/exs-dcapsac0916s73d2ump0/sync/exe-dcapsas0916s73d2uo40)

- **Hosted rollout recheck:** Release CI completed with all four jobs green. Render lists one Free Docker service in Singapore with auto-deploy off and `/health/ready`. Deploy `dep-dcaq0nqvcj2c73ari7gg` used the verified SHA and returned `update_failed`. Application logs identify a missing file during PostgreSQL CA loading. The service inventory showed the Blueprint non-secret settings and no `sync: false` variables. Supabase read-only SQL returned zero public tables and no installed pgvector version. [Release CI](https://github.com/NUTTYX4/MatchInfluence/actions/runs/47680482264)

## CP-15 Takeover, Supabase Rehearsal, CP-15X & Cold-Start UX Verification · 2026-12-06

1. **Backend Regression Suite (`python -m pytest -q`):** **`60 passed` in `36.33s`** (`0` failures, `0` skipped), including `tests/test_cp15_staging_and_pilot.py` (fail-closed missing CA handling + validation, Resend/Postmark/Brevo/SendGrid HTTPS email payloads + outbox scrubbing, `adaptive_profile_relevance` polysemous hard-negative filtering + `cp11_default` preservation, `adaptive_qualified` unpriced preservation, synthetic loader non-synthetic creator guard, and `CP-16` pilot CLI fail-closed approval + idempotency + TTL purge).
2. **Zero-Waiver Lightweight Python Security Audit (`pip-audit -r requirements-lightweight.txt --desc off`):** **`No known vulnerabilities found`** (`exit 0`).
3. **Frontend Checks (`frontend-ui`):** `oxlint` **`Found 0 warnings and 0 errors`** (`12ms`); `tsc -b && vite build` passed (`253ms`, main JS `335.94 kB` / `99.68 kB` gzipped, main CSS `47.79 kB` / `8.91 kB` gzipped, lazy `Analytics` JS `385.04 kB` / `110.67 kB` gzipped); `npm audit --omit=dev` **`found 0 vulnerabilities`**.
4. **Browser E2E & Cold-Start Reconnection (`Playwright Chromium`, `verify_v2_workflows_browser.mjs` + simulated `503` verification):**
   - `12 / 12` responsive viewport checks across `320×568`, `390×844`, `768×1024`, `1024×768`, `1440×900`, `1920×1080` passed with `0 px` overflow (`all_viewports_passed: true`, `0` console errors, `0` page errors).
   - Shortlist reload persistence, explicit note clearing, feedback submission, and creator comparison sheet verified (`docs/evidence/v2/browser_workflows.json`).
   - Simulated `503` `/auth/me` boot + `/health/ready` recovery verified `Workspace Reconnecting` session-preserving overlay (`authMeCount: 3`), single `/match` request across SPA route transitions (`firstMatchCount: 1`, `afterRouteSwitchMatchCount: 1`), and explicit refresh (`afterExplicitRefreshMatchCount: 2`) under `prefers-reduced-motion: reduce`.
   - Firefox (`1572`) and WebKit (`2388`) Playwright binaries are not installed locally (`firefox: false`, `webkit: false`).
5. **Disposable PG 17.10 + `pgvector 0.8.2` Supabase Rehearsal & `50 -> 500` Stages:**
   - `init_supabase_staging.py --apply` (`docs/evidence/v2/supabase_init_rehearsal.json`): `pgvector 0.8.2` installed in `extensions`, Alembic `f6a7b8c9d0e1` reached head, `18/18` public tables, `vector(384)`, RLS enabled on all `18` tables, `0` `PUBLIC`/`anon`/`authenticated` table grants, `anon` role read blocked, runtime role DDL & `alembic_version` writes blocked.
   - `load_staging_synthetic_catalogue.py --stages 50,100,250,500` (`docs/evidence/v2/synthetic_scale_acceptance_50_500.json`, labeled `local_disposable_supabase_rehearsal`): `1.0` vector coverage ratio across all stages, `667.24 ms` ONNX FP32 precomputation for `900` unique creators, `2.6641 MiB` final `influencer_vectors`, `100%` required-platform compliance, matching p50 `33.06 ms` / p95 `47.45 ms` and FTS p95 `5.56 ms` at `N=500`.
6. **CP-15X Champion vs. Challenger Evaluation (`benchmark_matching_cp15x.py` -> `docs/evidence/v2/matching_cp15x.json`):**
   - Checksum-verified ONNX FP32 (`208.08 MiB` RSS, `100%` deterministic): `F_adaptive_qualified` (`0.614` held-out NDCG@10, `0.46` P@5, `0.70` Recall@10, `0.432` irrelevant rate, `0.728 ms` rank) vs champion `A_cp11_default` (`0.586` NDCG@10, `0.42` P@5, `0.65` Recall@10, `0.455` irrelevant rate, `0.459 ms` rank). `cp11_default` retained as default until live hosted validation.
7. **Remote 4-Job GitHub Actions CI (`9752b426698c57a82b09da86d5611fd143046784`):**
   - Development (`production/frontend-experience`): [Run `47684712143`](https://github.com/NUTTYX4/MatchInfluence/actions/runs/47684712143) — `backend-tests`, `frontend-build`, `docker-build-and-smoke`, and `lightweight-onnx-pgvector` all `completed | success`.
   - Release (`production/pre-production-testing`): [Run `47685290169`](https://github.com/NUTTYX4/MatchInfluence/actions/runs/47685290169) — `backend-tests`, `frontend-build`, `lightweight-onnx-pgvector`, and `docker-build-and-smoke` all `completed | success`.
8. **Hosted DB Initialization Support Checks (`2026-12-06`):**
   - **Targeted Pytest (`python -m pytest tests/test_cp15_staging_and_pilot.py -q`):** **`8 passed` in `9.49s`**, including Supavisor `<role>.<project_ref>` parsing, `CredReadW` explicit lookup safety, and migration/runtime role separation.
   - **Disposable PG 17.10 + `pgvector 0.8.2` Auto-Role & Pool Rehearsal (`supabase_init_rehearsal.json`):** Verified automatic least-privilege role creation (`created_runtime_role:mi_runtime_user`), `18` public tables, `f6a7b8c9d0e1`, `pgvector 0.8.2`, RLS on all `18` tables, `anon_role_read_blocked: true`, `ddl_blocked: true`, `alembic_version_write_blocked: true`, and `bounded_pool_concurrent_ok: true` (`pool_size=2, max_overflow=0, statement_cache_size=0`).
   - **Local CA & Credential Audit:** Verified `Supabase Root 2021 CA` (`1,367` bytes, SHA-256 `700723581420dd1ac98fd7e9ac529f0ef210eadcaf87fc868a3ad7d114c2f3b7`) staged to gitignored `tmp/supabase-ca.pem`; confirmed `MIGRATION_DATABASE_URL` and staging `DATABASE_URL` are not yet present in OS env or explicit `MatchInfluence/*` Windows Credential Manager entries.
