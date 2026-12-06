# CP-09 release readiness

External review and local release acceptance remain open. The current scope is local verification before any Railway staging work.

| Area | Evidence status |
|---|---|
| Provider configuration and connectivity | Documented per integration. YouTube live functionality passed. Apify metadata access passed. |
| Sidebar and Settings polish | Implemented and fixture-browser tested. Independent review pending. |
| Windows startup | Same-origin and Vite preflight tested. Real customer account tests pending. |
| Live transactional delivery and OAuth/CAPTCHA | Sender authorization, mailbox confirmations and consent pending. |
| Live campaign and creator ingestion | Configured model availability, QA session and approved batch allowance pending. |
| Docker and production smoke | Docker daemon unavailable in the local check. |

Production blockers include historical credential rotation, ChromaDB advisory exception review, trusted proxy configuration, recovery token storage and expiry, provider billing and quota enforcement, production sender domain, OAuth callbacks and CAPTCHA settings, and Railway staging validation. [Security backlog](SECURITY.md) · [Local test plan](LOCAL_TEST_PLAN.md)
