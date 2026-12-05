# ==========================================
# Stage 1: Build React Frontend (Vite)
# ==========================================
FROM node:22-alpine AS frontend-builder
WORKDIR /frontend
COPY frontend-ui/package.json frontend-ui/package-lock.json ./
RUN npm ci
COPY frontend-ui/ ./
RUN npm run build

# ==========================================
# Stage 2: Production FastAPI Runtime (CPU-Only)
# ==========================================
FROM python:3.11-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/app/.cache/huggingface \
    SENTENCE_TRANSFORMERS_HOME=/app/.cache/huggingface \
    STATIC_DIST_DIR=/app/frontend-ui/dist \
    CHROMA_DB_PATH=/data/chroma \
    PORT=8000

WORKDIR /app

# Install minimal system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Install CPU-only PyTorch first to avoid multi-GB CUDA wheels, then pinned app requirements
COPY requirements.txt ./
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch==2.6.0+cpu && \
    pip install --no-cache-dir -r requirements.txt

# Copy backend source, migrations, and compiled SPA assets
COPY app ./app
COPY alembic ./alembic
COPY alembic.ini ./alembic.ini
COPY scripts ./scripts
COPY --from=frontend-builder /frontend/dist ./frontend-ui/dist

# Non-root user and persistent data/cache directories
RUN useradd -m -u 10001 appuser && \
    mkdir -p /data/chroma /app/.cache/huggingface && \
    chown -R appuser:appuser /app /data && \
    chmod +x /app/scripts/start.sh

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS http://127.0.0.1:${PORT}/health/live || exit 1

CMD ["/app/scripts/start.sh"]
