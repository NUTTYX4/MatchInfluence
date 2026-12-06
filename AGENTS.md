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


## Repository Organization & Branch Strategy (`CP-15A` / `CP-15B`)

- **Branching:**
  - `production/frontend-experience`: active development, experiments, and routine implementation.
  - `production/pre-production-testing`: organized, CI-verified release candidates and private Railway staging deployments only (no direct unverified commits).
  - `main`: approved production releases only (never merge without explicit owner approval).
- **Directory Layout:**
  - `app/`, `frontend-ui/`, `alembic/`, `tests/`, `.github/workflows/`: application, migrations, tests, and CI.
  - `engineering/deployment/`: lightweight production Dockerfile & deployment config (`Dockerfile` at root retained for legacy rollback).
  - `engineering/benchmarks/`: reproducible offline & container benchmark scripts.
  - `engineering/validation/`: browser E2E, synthetic fixtures, and `repo_hygiene.py` validator.
  - `engineering/utilities/`: developer & artifact-packaging utilities (`scripts/start.sh` retained at `scripts/` for container startup compatibility).
  - `engineering/legacy/`: retired scripts preserved for reference.
  - `docs/`: continuity logs at root (`PROJECT_STATUS.md`, `TASK_BACKLOG.md`, `HANDOFF.md`, `TEST_REPORT.md`, `DECISION_LOG.md`, `REVIEW_QUEUE.md`, `CHANGELOG_DEV.md`, `INDEPENDENT_REVIEW.md`, `TOOLCHAIN.md`), with categorized subdirs `docs/architecture/`, `docs/operations/`, `docs/security/`, `docs/evidence/`, and `docs/archive/`.
- **Hygiene Gate:** Run `python engineering/validation/repo_hygiene.py` before committing. Never commit `.env`, database dumps, `*.onnx` binaries, or machine-specific absolute paths.
