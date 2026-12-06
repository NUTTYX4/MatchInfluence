#!/usr/bin/env python3
"""
CP-15C — Build-time ONNX FP32 artifact fetcher & SHA-256 verifier.

Reads `manifest.json`, downloads every pinned file from `source_base_url`,
and enforces exact SHA-256 checksum parity before the image build can succeed.
"""
from __future__ import annotations

import hashlib
import json
import sys
import urllib.request
from pathlib import Path


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    work_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")
    manifest_path = work_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    base = manifest["source_base_url"].rstrip("/")

    for local_name, remote_path in manifest["files"].items():
        url = f"{base}/{remote_path}"
        dest = work_dir / local_name
        print(f"Downloading {url} -> {dest.name}", flush=True)
        req = urllib.request.Request(url, headers={"User-Agent": "MatchInfluence-Build/1.0"})
        with urllib.request.urlopen(req, timeout=120) as resp, dest.open("wb") as out:
            while True:
                buf = resp.read(1024 * 1024)
                if not buf:
                    break
                out.write(buf)
        actual = sha256_file(dest)
        expected = manifest["sha256"][local_name]
        if actual != expected:
            print(f"ERROR: SHA-256 mismatch for {local_name}: actual={actual} expected={expected}", file=sys.stderr)
            return 1
        print(f"Verified {local_name}: {actual}", flush=True)

    print("ALL_ONNX_ARTIFACTS_VERIFIED", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
