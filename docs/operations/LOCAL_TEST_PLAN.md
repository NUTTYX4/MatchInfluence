# CP-09 local test plan

1. Record provider readiness before opening the QA account. Keep inference within an approved allowance and obtain specific approval for paid actor execution. [Provider report](PROVIDER_VERIFICATION.md)
2. Run `node scripts/verify_cp09_sidebar.mjs` with Playwright and Chrome. Set `CP09_EVIDENCE_DIR` to save screenshots and `CP09_RECORD_VIDEO=1` to record the transitions. This check intercepts fetch calls and uses a synthetic profile.
3. Use a separate disposable local PostgreSQL database for `python -m pytest -q tests` and the CP-08 script. The pytest fixture truncates tables. Pass the isolated connection through `TEST_DATABASE_URL`. Keep external API keys blank and ingestion disabled for fixture runs. Set `CP08_EVIDENCE_DIR` for an independent browser evidence run.
4. Start the same-origin app and follow registration, verification and recovery with the dedicated mailbox. The owner supplies secrets locally, confirms receipt and completes provider consent. Capture only sanitized outcomes.
5. Confirm campaign extraction and currency, matching, estimates and CSV using the accepted QA session. Record actual inputs and API outcomes with customer data omitted. Use disposable users for isolation checks.
6. Run the backend audit, frontend lint and build, Chromium checks, other installed browser engines, and Docker smoke. Record failures and unexecuted checks in the test report. Publish the checkpoint for independent review.

The Docker smoke can follow the production job in `.github/workflows/ci.yml` with fresh synthetic credentials, a disposable PostgreSQL container, and an internal local network. Use container-local probes to avoid publishing any port. Keep production credentials out of the build context and container environments.

## CP-09C Gmail acceptance · 2026-12-06

Use the verified QA account. After password recovery, verify login, Remember Me, survival across reload, profile retrieval and logout, then confirm an anonymous profile request returns 401. Run the invalid-password case with live CAPTCHA enabled. Confirm the recovery link in the inbox and test login with the newly set application password.
