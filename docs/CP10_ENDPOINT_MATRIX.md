# CP-10 endpoint matrix

28 method/path pairs retrieved from the running app's OpenAPI document. Inputs below use the exact request schema or parameter names. Observed is from safe unauthenticated probes unless the test report names a separate run. Prior live email checks were not repeated. OAuth consent and ingestion were excluded. The campaign suite separately exercised the five authorized Gemini brief requests.

| Method and path | Authentication | CSRF | Input | Expected success and unauthorized | Expected invalid input | Observed | Feature | Remaining limit |
|---|---|---|---|---|---|---|---|---|
| `GET /auth/config` | Public | - | ? | 200 flags | - | 200 | Sign-in configuration | Flags only |
| `POST /auth/register` | Public + CAPTCHA | - | UserRegister | 201 account | 422 body; CAPTCHA can reject | 422 | Registration | Valid registration uses isolated fixture |
| `POST /auth/verify-email` | Verification token | - | VerifyEmailRequest | 200 verifies | 422 body; invalid token rejected | 422 | Verification link | Live success at CP-09C |
| `POST /auth/resend-verification` | Public; rate-limited | - | ResendVerificationRequest | 200 generic | 422 body | 422 | Verification resend | Valid send omitted |
| `POST /auth/login` | Public + CAPTCHA | - | UserLogin | 200 session; 401 wrong password | 422 body | 422 | Sign in | Interactive suite separate |
| `POST /auth/refresh` | Refresh cookie | Required | - | 200 rotates session; 401 stale cookie | 403 missing CSRF | 403 | Session renewal | Rotation tested by browser suite |
| `POST /auth/logout` | Cookie session if present | Required if CSRF cookie exists | - | 200 clears cookies and revokes session | 403 invalid CSRF when required | Skipped | Sign out | Browser suite exercises before anonymous check |
| `POST /auth/forgot-password` | Public; rate-limited | - | ForgotPasswordRequest | 200 generic | 422 body | 422 | Recovery request | Prior live success; valid send omitted |
| `POST /auth/reset-password` | Recovery token | - | ResetPasswordRequest | 200 updates password | 422 body; invalid token rejected | 422 | Set new password | Prior live success |
| `GET /auth/me` | Access session | - | ? | 200 own profile; 401 anonymous | - | 401 | Session and profile | Browser suite exercises |
| `PUT /auth/me` | Access session | Required | UserProfileUpdate | 200 updates own profile; 401 anonymous | 422 invalid fields; 403 CSRF | 401 | Settings save | Live profile mutation pending |
| `GET /auth/oauth/google/start` | Public | OAuth state | - | 302 to Google | Provider config or rate gate | 302 | Google sign-in | Consent omitted |
| `GET /auth/oauth/google/callback` | OAuth state + authorization code | OAuth state | code, state, error | 302 after successful login | 400 missing/mismatched state; 401 failed validation | 400 | Google return | No live consent |
| `GET /auth/oauth/microsoft/start` | Public | OAuth state | - | 302 to Microsoft | Provider config or rate gate | Skipped | Microsoft sign-in | Deferred |
| `GET /auth/oauth/microsoft/callback` | OAuth state + authorization code | OAuth state | code, state, error | 302 after successful login | 400 missing/mismatched state; 401 failed validation | Skipped | Microsoft return | Deferred |
| `GET /health/live` | Public | - | ? | 200 live | - | 200 | Liveness | Verified |
| `GET /health/ready` | Public | - | ? | 200 ready; 503 degraded | - | 200 | Readiness | Verified |
| `GET /api/health` | Public | - | ? | 200 online | - | 200 | API health | Verified |
| `POST /campaigns` | Access session | Required | CampaignCreate | 201 owned campaign; 401 anonymous | 422 invalid fields; 403 CSRF | 401 | Confirm and create | Five real writes passed |
| `GET /campaigns` | Access session | - | limit, offset | 200 scoped page; 401 anonymous | 422 invalid paging | 401 | Campaign history | Authenticated paging checked in browser |
| `GET /campaigns/{campaign_id}` | Access session + campaign ownership | - | campaign_id | 200 saved fields; 401 anonymous; 404 different owner | 422 malformed ID | 401 anonymous; five live reads passed | Saved editor | Ownership also checked in isolated regression |
| `PUT /campaigns/{campaign_id}` | Access session + campaign ownership | Required | CampaignUpdate | 200 same ID; 401 anonymous; 404 different owner | 422 fields or confirmation; 403 missing CSRF | 401 anonymous; five live edits passed | Save and rematch | Revision and stale state also checked in isolated regression |
| `POST /campaigns/analyze` | Access session | Required | AnalyzeBriefRequest | 200 draft; 401 anonymous | 422 invalid prompt; 403 CSRF | 401 | Extract brief | Five real Gemini drafts passed |
| `POST /campaigns/generate` | Access session | Required | CampaignGenerateRequest | 201 owned campaign; 401 anonymous | 422 invalid or unresolved brief; 403 CSRF | 401 | Generate directly via API | Frontend uses analyze + create |
| `POST /influencers/ingest` | Admin session or service key | Admin cookie only | IngestRequest | 200 coordinated ingest; 401/403 denied | 422 invalid request | Skipped | Service ingestion | Skipped in populated app |
| `GET /influencers` | Access session | - | limit, offset, platform | 200 creator page; 401 anonymous | 422 invalid platform or paging | 401 | Creator catalog API | Frontend discovery relies on matching |
| `POST /match` | Access session + campaign ownership | Required | MatchRunRequest | 200 persisted match run; 401 anonymous; 404 unavailable campaign | 422 invalid input; 403 CSRF | 401 | Discover Creators | Live initial and revised runs passed for all five |
| `GET /campaigns/{campaign_id}/analytics` | Access session + campaign ownership | - | campaign_id | 200 campaign estimates; 401 anonymous; 404 unavailable campaign | 422 malformed ID | 401 | Analytics and browser CSV | Five current-run and browser CSV comparisons passed |

FastAPI also serves the OpenAPI document, development API documentation, and SPA/static routes. Those are outside the customer API matrix. CSV export is a frontend operation. The OpenAPI schema has no delete endpoint and no standalone creator detail endpoint.

[Sanitized route evidence](evidence/cp10-local-acceptance/routes.json)
