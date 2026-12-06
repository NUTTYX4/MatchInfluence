# MatchInfluence V3 — System Architecture

## Core Components

- **Application Server:** FastAPI (async Python 3.11) serving REST APIs and (in single-service mode) the compiled React SPA.
- **System of Record:** PostgreSQL (managed) accessed via async SQLAlchemy + `asyncpg` and versioned via Alembic migrations.
- **Vector Search:** ChromaDB persisted to a dedicated volume (`CHROMA_DB_PATH`), synchronized from PostgreSQL via a recoverable `vector_sync_outbox` table.
- **Embeddings:** Local CPU-only HuggingFace `all-MiniLM-L6-v2` (384-dimensional, lazily initialized).
- **External Services (Optional / Configurable):** OpenAI-compatible LLM (brief analysis & match rationales), Google Gemini + YouTube Data API + Apify (bounded batch ingestion, disabled by default), SMTP transactional email, Google OIDC, Microsoft Entra ID OIDC, Google reCAPTCHA.

*(Updated continuously as Phases 3–7 are implemented.)*
