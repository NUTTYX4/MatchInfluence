# MatchInfluence — Agent Operating Instructions (`AGENTS.md`)

This repository is engineered for durable, resumable autonomous development across Google Antigravity, OpenAI Codex, and external review by ChatGPT.

## Mandatory Session Recovery Protocol

Before modifying any application code, migrations, or configuration, EVERY agent MUST:

1. Fetch remote updates and inspect `git status`, active branch, and recent commits (`git log -n 10 --oneline`).
2. Read the continuity documents in order:
   - `docs/PROJECT_STATUS.md`
   - `docs/TASK_BACKLOG.md`
   - `docs/HANDOFF.md`
   - `docs/TEST_REPORT.md`
   - `docs/DECISION_LOG.md`
   - `docs/REVIEW_QUEUE.md`
3. Read `.agents/skills/project-continuity/SKILL.md` and `docs/TOOLCHAIN.md`.
4. Verify the latest checkpoint commit and inspect any uncommitted changes before resuming the next pending task.

## Non-Negotiable Rules

- Never commit secrets, API keys, passwords, tokens, or machine-specific absolute paths.
- Never fabricate test results, disable tests to hide failures, or present mocked data as real data.
- Never introduce production authentication bypasses or auto-deploy to production.
- Never force-push, delete branches, rewrite history, or merge to `main` without explicit user approval.
- Update `docs/TASK_BACKLOG.md`, `docs/PROJECT_STATUS.md`, `docs/HANDOFF.md`, `docs/TEST_REPORT.md`, `docs/CHANGELOG_DEV.md`, and `docs/REVIEW_QUEUE.md` incrementally at every meaningful checkpoint and push to the active development branch.
- Distinguish `IMPLEMENTED` (code written), `VERIFIED` (required tests actually executed and passed), and `REVIEWED` (separate review pass completed — distinguish Antigravity self-review from external ChatGPT review).
- Stop at the **Backend Approval Gate** before starting `production/frontend-experience`.
