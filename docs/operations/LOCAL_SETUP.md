# Local startup and acceptance

Use a local PostgreSQL database you control. The startup preflight checks the configured database's Alembic revision using a read-only connection. Review pending migrations before applying them to that database.

From the repository root in PowerShell:

```powershell
py -3.11 -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.lock
npm.cmd --prefix frontend-ui ci
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/start-local.ps1 -CheckOnly
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/start-local.ps1
```

Use the first three commands for an unprepared checkout. Populate a local ignored `.env` using `.env.example`. Set `FRONTEND_URL=http://localhost:8000` for acceptance. Keep automatic database creation and ingestion disabled, CSRF and rate limiting enabled, and secure-cookie enforcement off for local HTTP. If preflight reports an outdated revision, confirm the configured database and review then run `.venv/Scripts/python.exe -m alembic upgrade head`.

Open `http://localhost:8000`. Check `/health/live` and `/health/ready`. Stop your prior server before starting a second instance on port 8000. The startup script suppresses HTTP access logs so email and OAuth callback query strings stay out of them.

For a smoke run alongside an existing server, pass `-Port 8011` and set `FRONTEND_URL=http://localhost:8011` in that shell. Use port 8000 for the registered OAuth callback URLs.

## Vite with hot reload

Set `FRONTEND_URL=http://localhost:5173` in the backend shell and include that exact origin in `ALLOWED_ORIGINS`. Run `scripts/start-local.ps1 -Vite` in PowerShell. From `frontend-ui` in a separate PowerShell, run:

```powershell
$env:VITE_API_URL = 'http://localhost:8000'
npm.cmd run dev -- --host localhost --port 5173 --strictPort
```

Open `http://localhost:5173`. Keep registration and recovery acceptance on the same-origin URL. Configure a sender authorized by the selected transport, and enter QA credentials only through the local app. [Provider verification](PROVIDER_VERIFICATION.md)

## CP-09C Gmail acceptance · 2026-12-06

Gmail SMTP is for local testing. Set the SMTP transport, Gmail host, port 587, STARTTLS, and the same authorized mailbox in SMTP_USERNAME and SMTP_FROM_EMAIL. Use an app password in the ignored local configuration. Generate distinct values for JWT_SECRET_KEY and INTERNAL_INGEST_API_KEY. Restart the backend after replacing local values. Rotating the JWT signing secret invalidates existing signed access tokens. For production email, retain the Resend HTTPS API adapter and configure a verified sender domain authorized for the production recipients.

## CP-10 local application checkpoint

Campaign inference is opt-in. Use `LLM_PROVIDER=gemini` with `LLM_MODEL_NAME=gemini-3.5-flash-lite` and the existing `GEMINI_API_KEY` in ignored local configuration. The default `LLM_PROVIDER=disabled` produces a labeled local fallback. `LLM_MATCH_EXPLANATIONS_ENABLED` defaults to false. Gemini discovery retains its independent `GEMINI_MODEL` setting. Run `node scripts/verify_cp10_campaigns.mjs` after starting the loopback app. Sign in interactively or provide `QA_APP_PASSWORD` through a local process environment.
