#!/usr/bin/env python3
"""
CP-15B — Lightweight Repository Hygiene Validator.

Checks tracked Git files for:
  1. Prohibited secret / credential files (.env, *.pem, *.key, credentials.json)
  2. Accidentally committed database or vector store files (*.sqlite3, *.dump, chroma_data/, *.onnx)
  3. Generated dependencies or build outputs (node_modules/, .venv/, frontend-ui/dist/)
  4. Oversized unexpected tracked files (> 5 MiB)
  5. Machine-specific absolute user paths in active source/config files
  6. Broken references to key deployment/CI files
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

PROHIBITED_PATTERNS = [
    re.compile(r"(^|/)\.env(\..+)?$"),
    re.compile(r"\.(pem|key|sqlite3|dump|onnx|safetensors)$", re.IGNORECASE),
    re.compile(r"(^|/)credentials\.json$", re.IGNORECASE),
    re.compile(r"(^|/)(chroma_data|node_modules|\.venv|frontend-ui/dist)/"),
]
ALLOWED_EXACT = {".env.example"}

ABS_PATH_RE = re.compile(r"(C:\\Users\\|C:/Users/|/Users/[A-Za-z0-9._-]+/|/home/[A-Za-z0-9._-]+/)")
SOURCE_EXTENSIONS = {".py", ".ts", ".tsx", ".js", ".mjs", ".yml", ".yaml", ".toml", ".sh"}
MAX_TRACKED_BYTES = 5 * 1024 * 1024  # 5 MiB

REQUIRED_PATHS = [
    "Dockerfile",
    "engineering/deployment/Dockerfile.lightweight",
    "scripts/start.sh",
    "requirements.txt",
    "requirements-lightweight.txt",
    "alembic.ini",
    "README.md",
    "AGENTS.md",
    "model_artifacts/all-MiniLM-L6-v2-onnx/manifest.json",
    "model_artifacts/all-MiniLM-L6-v2-onnx/LICENSE_NOTICE.txt",
]


def _tracked_files() -> list[str]:
    proc = subprocess.run(
        ["git", "ls-files"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


def main() -> int:
    errors: list[str] = []
    tracked = _tracked_files()

    for rel in tracked:
        if rel in ALLOWED_EXACT:
            continue
        for pat in PROHIBITED_PATTERNS:
            if pat.search(rel):
                errors.append(f"Prohibited tracked file: {rel}")
                break

        full = REPO_ROOT / rel
        if not full.is_file():
            continue

        size = full.stat().st_size
        if size > MAX_TRACKED_BYTES:
            errors.append(f"Oversized tracked artifact ({size / (1024*1024):.2f} MiB > 5 MiB): {rel}")

        if full.suffix.lower() in SOURCE_EXTENSIONS and rel != "engineering/validation/repo_hygiene.py":
            try:
                content = full.read_text(encoding="utf-8", errors="ignore")
                if ABS_PATH_RE.search(content):
                    errors.append(f"Machine-specific absolute path detected in tracked source file: {rel}")
            except Exception:
                pass

    for req in REQUIRED_PATHS:
        if not (REPO_ROOT / req).is_file():
            errors.append(f"Required repository file missing: {req}")

    if errors:
        print("REPO_HYGIENE_FAILED:")
        for e in errors:
            print(f"  - {e}")
        return 1

    print(f"REPO_HYGIENE_OK ({len(tracked)} tracked files verified, 0 violations)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
