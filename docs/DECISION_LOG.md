# MatchInfluence V3 — Architecture & Engineering Decision Log

| ID | Date | Decision | Rationale | Status |
| :--- | :--- | :--- | :--- | :--- |
| `DEC-001` | 2026-12-06 | Base `production/backend-hardening` on `main` (`b2c605d`), not `origin/backend/ready` | `origin/backend/ready` is 20 commits behind `main`; its 2 unique commits (`e2cddf4`, `67cb78c`) are superseded by `main` | Accepted |
| `DEC-002` | 2026-12-06 | Install shared skills at `.agents/skills/` and keep machine-specific `SKILLS_INVENTORY.md` gitignored | Ensures reproducibility across Codex and Antigravity while keeping committed docs free of local paths | Accepted |
| `DEC-003` | 2026-12-06 | Preserve PostgreSQL + SQLAlchemy + Alembic + ChromaDB + FastAPI + React/Vite core architecture | Avoids unnecessary rewrite or microservices; adds minimal recoverable Postgres-to-Chroma outbox instead of introducing Redis/Celery | Accepted |
| `DEC-004` | 2026-12-06 | Use Argon2id for new password hashes with transparent bcrypt legacy verification & rehash | Meets modern OWASP password storage guidance while maintaining zero-downtime compatibility for existing bcrypt accounts | Accepted |
| `DEC-005` | 2026-12-06 | Use configurable token TTLs: Access `15m`, Refresh `7d` (Remember-Me `30d`), Recovery `15m`, Verification `24h` | Minimizes blast radius of stolen access tokens while supporting seamless refresh rotation and session-family revocation | Accepted |

## CP-11 matching and metric checkpoint

CP-11 applies a bounded topical retrieval and evidence qualifier before ranking with existing business signal weights. The [benchmark](CP11_MATCHING_EVALUATION.md) documents catalogue coverage and weaknesses.
