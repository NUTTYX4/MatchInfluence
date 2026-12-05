---
name: project-continuity
description: >-
  Maintain durable project state across OpenAI Codex, Google Antigravity,
  context resets, quota exhaustion, and new sessions. Use at the start of any
  session, before modifying code, after completing each milestone or task slice,
  and before ending or handing off a session.
---

# Project Continuity

Maintain accurate, repository-backed state so any coding agent can resume work
safely after quota exhaustion, context resets, restarts, or agent handoffs.

## Mandatory Pre-Edit Read Protocol

Before modifying any code, migrations, or configuration, read:

1. `AGENTS.md`
2. `docs/PROJECT_STATUS.md`
3. `docs/TASK_BACKLOG.md`
4. `docs/HANDOFF.md`
5. `docs/TEST_REPORT.md`
6. `docs/DECISION_LOG.md`
7. `docs/REVIEW_QUEUE.md`

Verify `git status`, active branch, and `git log -n 5 --oneline` against `docs/HANDOFF.md`.

## Incremental Checkpoint Protocol

Never wait until the entire project is completed to record progress. At every
meaningful milestone:

1. Update `docs/TASK_BACKLOG.md` (exact status: `TODO`, `IN_PROGRESS`, `IMPLEMENTED`, `VERIFIED`, `REVIEWED`, `FAILED`, `BLOCKED`, `DEFERRED`).
2. Recalculate counts and percentages in `docs/PROJECT_STATUS.md` directly from the backlog.
3. Append executed test commands and results to `docs/TEST_REPORT.md` (save raw logs in `docs/evidence/`).
4. Update `docs/HANDOFF.md`, `docs/CHANGELOG_DEV.md`, `docs/DECISION_LOG.md`, and `docs/REVIEW_QUEUE.md`.
5. Run relevant verification, inspect `git diff`, verify no secrets or local paths are staged, commit with task IDs, and push to the development branch.

## Guardrails

- Never include a commit's own hash inside a file in that same commit.
- Never claim `VERIFIED` without executed, passing test evidence.
- Never write secrets, tokens, or machine-specific absolute paths into tracked docs.
