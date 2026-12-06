
# CP-09A provider verification

2026-12-06 · Tested baseline `5dacfe30b27c45129703e53b95fa52d58711409e` on `production/frontend-experience`. Configuration was read through the application's Pydantic settings and checked against local dotenv presence. Process environment takes precedence.

| Integration | Configuration present | Enabled | Authentication | Connectivity | Functional operation | Sanitized evidence and corrective action | Status |
|---|---|---|---|---|---|---|---|
| Configured LLM | Yes | Yes | Not tested | Yes | Not tested | GitHub Models catalog responded with a body that failed JSON decoding. The adapter expects JSON from `/chat/completions`. Confirm service availability and the exact model identifier before an approved inference request. | FAIL |
| Gemini | Yes | Yes | Not tested | Yes | Not tested | Configured model metadata returned HTTP 404 `NOT_FOUND`. Confirm the exact model available to the project and its generation support. | FAIL |
| YouTube Data API v3 | Yes | Yes | Yes | Yes | Yes | One public `channels.list` lookup returned HTTP 200 and the expected channel structure. | PASS |
| Apify | Yes | Yes for direct/manual use | Yes | Yes | Not tested | Account and configured actor metadata returned HTTP 200. The application passes usernames and expects dataset profiles. Execution and output compatibility require a separately approved bounded run. | CONFIGURED — LIVE TEST REQUIRED |
| Transactional email | Yes after CP-09C update | Yes, Resend HTTPS API | Not independently confirmed | Yes | No | CP-09A domain listing returned HTTP 401 and the sender was initially blank. The owner then configured a Resend test-domain sender. One real resend attempt returned HTTP 403. Confirm the exact rejection in Resend Logs and use a sender authorized for the QA recipient. | FAIL |
| Google OAuth | Yes | No | Not tested | Yes | Not tested | Metadata HTTP 200 and exact localhost callback configured. Enable locally after confirming registration and complete consent. | CONFIGURED — LIVE TEST REQUIRED |
| Microsoft OAuth | Yes | No | Not tested | Yes | Not tested | Metadata HTTP 200 for the `common` authority. A tenant allowlist is nonempty and the localhost callback matches. Confirm supported account type and allowed tenant during consent. | CONFIGURED — LIVE TEST REQUIRED |
| reCAPTCHA v3 | Yes | No | Not tested | Not tested | Not tested | Site and secret keys present and effective hostname list includes localhost. Enable locally and test fresh login/register tokens in the browser. | CONFIGURED — LIVE TEST REQUIRED |

No inference request was sent after the failed catalog/model checks. Gemini quota and chat authorization remain untested. CP-09A opened no account, sent no email and started no actor.

## Local readiness

- Local virtualenv loaded app settings and connected to loopback PostgreSQL. A read-only query confirmed Alembic revision and repository head both at `b2c3d4e5f6a7`.
- Both FastAPI health endpoints returned HTTP 200 at `http://localhost:8000`. Readiness reported PostgreSQL and ChromaDB healthy.
- Local development targets the same-origin URL. CSRF and rate limiting are enabled. Cookie configuration is host-only, SameSite Lax and uses local HTTP. Automatic schema creation and background ingestion are disabled. Email verification is required.
- Vite dependencies and a compiled bundle exist. The API client defaults to the serving origin when `VITE_API_URL` is unset. A fresh build belongs to the UI/startup checks.
- Git ignores `.env`, `.venv` and `frontend-ui/.env.local`. No live env files appeared in the tracked env-file check.

[Resend API key permissions](https://resend.com/changelog/new-api-key-permissions)

## CP-09C transactional delivery follow-up

The QA application account exists and remains unverified. The app's resend endpoint returned its generic HTTP 200 response. The new outbox record shows one failed delivery, provider HTTP 403 and an empty message body. The provider response body was excluded from the evidence. Resend’s test-domain recipient policy is a likely cause. Check the exact reason in the provider dashboard and supply an authorized sender or approved transport before repeating the request. [Resend Logs and 403 guidance](https://resend.com/changelog/improved-logs-visibility)

## CP-09C Gmail acceptance · 2026-12-06

Gmail SMTP replaced Resend for local acceptance. The configured Gmail mailbox authenticated with SMTP 235 on port 587 after STARTTLS 220 with certificate validation and TLS 1.3. The local From address was aligned to the authenticated mailbox. The app accepted one verification resend and one recovery request. Each outbox row recorded one attempt, sent status, and an empty body. The owner confirmed verification email receipt and completed the localhost link. PostgreSQL confirmed the existing QA account is verified. Recovery SMTP acceptance passed. Inbox receipt and completion remain pending.

Gemini authenticated catalog returned HTTP 200, but the configured model was absent from the generation-capable results and its direct metadata lookup returned 404. Select an eligible model before attempting inference. Runtime Google and Microsoft flags are enabled and callbacks match the expected localhost routes. The Microsoft authority and tenant allowlist were syntax-checked. CAPTCHA is enabled and permits localhost. Interactive OAuth and CAPTCHA evidence remain separate.

The owner confirmed receiving the recovery email, completing the local reset and signing in with Remember Me. PostgreSQL independently confirmed consumption of the reset token and an active Remember Me session.

## CP-10A · 2026-12-06

GitHub Models is retired according to GitHub. Its configured OpenAI-compatible adapter therefore has no live inference result. The configured Gemini model now returned metadata HTTP 200 and advertises generateContent. The authenticated catalog returned compatible Flash/Flash-Lite candidates. Metadata confirms visibility. Billing and an actual generation request remain unverified. Google config was unchanged and its start redirect was observed. Microsoft OAuth is deferred. Successful Gmail, YouTube and Apify tests were not repeated. [GitHub Models retirement](https://docs.github.com/en/github-models)

## CP-10 follow-up · 2026-12-06

On the owner-confirmed Gemini Free tier project with billing disabled, one direct Gemini 3.5 Flash-Lite request returned real structured output. The incomplete travel probe preserved missing budget, reach and currency, but inferred an audience. The application still targets the retired GitHub Models endpoint. No automatic provider switch, follow-up inference, or scraping occurred. [Gemini probe](evidence/cp10-local-acceptance/gemini-inference.json)

## CP-10 local application checkpoint

**Gemini application inference VERIFIED.** The local runtime uses `LLM_PROVIDER=gemini`, `LLM_MODEL_NAME=gemini-3.5-flash-lite` and the existing `GEMINI_API_KEY`. Five application `/campaigns/analyze` requests on the owner-confirmed Free tier returned live Gemini output. Deterministic fallback is labeled separately. Match explanations are opt-in and were disabled during acceptance. Discovery uses its separate model setting. GitHub Models is retired. Google consent is unverified, Microsoft OAuth is deferred, and earlier Gmail delivery, YouTube channel and Apify metadata outcomes were carried forward. [Application evidence](evidence/cp10-local-acceptance/campaigns/results.json)
