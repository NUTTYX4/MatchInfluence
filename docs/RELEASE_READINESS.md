# CP-09 release readiness

External review and local release acceptance remain open. The current scope is local verification before any Railway staging work.

| Area | Evidence status |
|---|---|
| Provider configuration and connectivity | Documented per integration. YouTube live functionality passed. Apify metadata access passed. |
| Sidebar and Settings polish | Implemented and fixture-browser tested. Independent review pending. |
| Windows startup | Same-origin and Vite preflight tested. Real customer account tests pending. |
| Live transactional delivery and OAuth/CAPTCHA | QA account exists and is unverified. Resend rejected one app resend with HTTP 403. Sender authorization, mailbox confirmations and consent pending. |
| Live campaign and creator ingestion | Configured model availability, QA session and approved batch allowance pending. |
| Docker and production smoke | Local Linux production image built. Disposable PostgreSQL migration, readiness, SPA, auth configuration and graceful shutdown passed. |

The CP-08 regression rerun passed 36 viewport checks and recorded zero console errors. Targeted CP-09 sidebar tests passed under installed Chrome. Playwright Firefox and WebKit binaries were unavailable. The Python audit skipped the CPU-specific Torch wheel and applied the documented ChromaDB exceptions.

INR support remains open. The campaign and creator schemas store numeric monetary amounts without currency metadata. Changing the reporting symbol does not establish comparable amounts. A live INR comparison and analytics export require persisted currency and a decision on historic creator pricing units.

Production blockers include historical credential rotation, ChromaDB advisory exception review, trusted proxy configuration, recovery token storage and expiry, provider billing and quota enforcement, production sender domain, OAuth callbacks and CAPTCHA settings, and Railway staging validation. [Security backlog](SECURITY.md) · [Local test plan](LOCAL_TEST_PLAN.md)

## CP-09C Gmail acceptance · 2026-12-06

Gmail local authentication and real verification passed. The QA account remains the existing account, now verified. Recovery email SMTP acceptance passed. Inbox confirmation, reset and browser session acceptance remain pending. The local Gmail adapter does not change the verified-domain requirement for production Resend.

Recovery receipt, password reset and new-password login with Remember Me are confirmed. Session persistence, logout, invalid-password behavior and OAuth require their acceptance evidence.

## CP-10A · 2026-12-06

CP-10 inventoried 221 existing creators but Chroma contains 15 unmatched vector IDs and zero matching UUIDs. The current application cannot return real creator matches from that index. No creator records have known prices. Persistent campaign currency and saved editing are required before acceptance. The requested five-campaign journey is pending. Microsoft OAuth deferred and Google consent unverified. Existing release security blockers remain open.

## CP-10 follow-up · 2026-12-06

The initial Chroma mismatch is repaired. The configured vector store now has all 221 creator IDs plus the 15 preserved orphan IDs. Existing creator prices remain unavailable. Full app inference, INR persistence and saved editing are still open, and no five-campaign end-to-end outcome is claimed.

## CP-10 local application checkpoint

**External review and production release gates remain open.** Five Chrome customer journeys passed locally. Match relevance is inconsistent on some topics. Creator pricing and verified geography are unavailable. Production blockers remain credential rotation, ChromaDB security exception approval, trusted-proxy configuration, recovery lifecycle safeguards, provider quota enforcement, the verified Resend sender domain, production OAuth and CAPTCHA configuration, and Railway staging verification. Google consent remains unverified and Microsoft OAuth is deferred. See [test coverage](TEST_REPORT.md) and [campaign outcomes](CP10_CAMPAIGN_ACCEPTANCE.md).

## CP-11 browser and release checkpoint

**Production release remains open.** Local CP-11 benchmark and isolated Chrome controls are verified. Populated CP-11 browser acceptance awaits QA sign-in. Catalogue coverage, pricing, geography, cross-browser evidence and the prior production security gates remain open. Google OAuth consent is unverified and Microsoft OAuth remains deferred. [Matching evaluation](CP11_MATCHING_EVALUATION.md) | [Control audit](CP11_CONTROL_AUDIT.md)
