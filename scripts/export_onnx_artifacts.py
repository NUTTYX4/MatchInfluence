#!/usr/bin/env python3
"""
CP-14C — Reproducible ONNX FP32 Model Artifact Packager.

Exports `sentence-transformers/all-MiniLM-L6-v2` (pinned revision
`1110a243fdf4706b3f48f1d95db1a4f5529b4d41`) to FP32 ONNX (`opset_version=14`),
copies tokenizer files, writes Apache-2.0 license attribution, and produces
`manifest.json` with SHA-256 checksums for zero-download production startup.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PINNED_MODEL_ID = "sentence-transformers/all-MiniLM-L6-v2"
PINNED_REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
DEFAULT_OUT_DIR = REPO_ROOT / "model_artifacts" / "all-MiniLM-L6-v2-onnx"
PYTORCH_IMAGE = "matchinfluence:cp11-local"
DOCKER_CONTEXT = "desktop-linux"


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _find_local_hf_snapshot(revision: str) -> Path | None:
    candidates = [
        Path.home() / ".cache" / "huggingface" / "hub" / "models--sentence-transformers--all-MiniLM-L6-v2" / "snapshots" / revision,
        Path(os.environ.get("HF_HOME", "")) / "hub" / "models--sentence-transformers--all-MiniLM-L6-v2" / "snapshots" / revision,
    ]
    for p in candidates:
        if p.is_dir() and (p / "model.safetensors").is_file():
            return p
    return None


EXPORT_INNER = r'''
from pathlib import Path
import torch
from transformers import AutoModel, AutoTokenizer

model_dir = Path("/model_src")
out_dir = Path("/export_out")
out_dir.mkdir(parents=True, exist_ok=True)

tokenizer = AutoTokenizer.from_pretrained(str(model_dir), local_files_only=True)
model = AutoModel.from_pretrained(str(model_dir), local_files_only=True)
model.eval()

class _OnnxWrapper(torch.nn.Module):
    def __init__(self, inner):
        super().__init__()
        self.inner = inner

    def forward(self, input_ids, attention_mask, token_type_ids):
        return self.inner(
            input_ids=input_ids,
            attention_mask=attention_mask,
            token_type_ids=token_type_ids,
            return_dict=True,
        ).last_hidden_state

wrapped = _OnnxWrapper(model)
wrapped.eval()

dummy = tokenizer(
    ["matchinfluence onnx fp32 export"],
    padding=True,
    truncation=True,
    max_length=256,
    return_tensors="pt",
)

fp32_path = out_dir / "model_fp32.onnx"
with torch.no_grad():
    torch.onnx.export(
        wrapped,
        (dummy["input_ids"], dummy["attention_mask"], dummy["token_type_ids"]),
        str(fp32_path),
        input_names=["input_ids", "attention_mask", "token_type_ids"],
        output_names=["last_hidden_state"],
        dynamic_axes={
            "input_ids": {0: "batch_size", 1: "sequence_length"},
            "attention_mask": {0: "batch_size", 1: "sequence_length"},
            "token_type_ids": {0: "batch_size", 1: "sequence_length"},
            "last_hidden_state": {0: "batch_size", 1: "sequence_length"},
        },
        opset_version=14,
        do_constant_folding=True,
    )

for fname in ("tokenizer.json", "tokenizer_config.json", "vocab.txt", "special_tokens_map.json", "config.json"):
    src = model_dir / fname
    if src.exists():
        (out_dir / fname).write_bytes(src.read_bytes())
print("EXPORT_FP32_OK", fp32_path.stat().st_size)
'''


LICENSE_NOTICE = """Model Artifact Attribution & License Notice
===========================================
Model: sentence-transformers/all-MiniLM-L6-v2
Pinned Revision: 1110a243fdf4706b3f48f1d95db1a4f5529b4d41
Source: https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2
License: Apache License 2.0 (https://www.apache.org/licenses/LICENSE-2.0)

This directory contains the FP32 ONNX export and tokenizer files derived
directly from the pinned Hugging Face revision above for local CPU inference
without runtime network downloads.
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="Package verified ONNX FP32 model artifacts (CP-14C)")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--model-dir", type=Path, default=None)
    args = parser.parse_args()

    model_dir = args.model_dir or _find_local_hf_snapshot(PINNED_REVISION)
    if model_dir is None:
        print(f"ERROR: Could not find pinned HF snapshot {PINNED_REVISION}", file=sys.stderr)
        return 1

    args.out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="mi_export_onnx_") as tmp_str:
        script_path = Path(tmp_str) / "export_inner.py"
        script_path.write_text(EXPORT_INNER, encoding="utf-8")
        cmd = [
            "docker", "--context", DOCKER_CONTEXT,
            "run", "--rm", "--user", "root",
            "-v", f"{model_dir}:/model_src:ro",
            "-v", f"{args.out_dir}:/export_out",
            "-v", f"{script_path}:/tmp/export_inner.py:ro",
            PYTORCH_IMAGE,
            "bash", "-lc",
            "pip install --no-cache-dir -q onnx==1.17.0 && python /tmp/export_inner.py",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            print(proc.stdout, proc.stderr, file=sys.stderr)
            return proc.returncode
        print(proc.stdout.strip())

    (args.out_dir / "LICENSE_NOTICE.txt").write_text(LICENSE_NOTICE, encoding="utf-8")

    tracked_files = ["model_fp32.onnx", "tokenizer.json", "tokenizer_config.json", "config.json"]
    checksums = {
        fname: _sha256_file(args.out_dir / fname)
        for fname in tracked_files
        if (args.out_dir / fname).is_file()
    }
    manifest = {
        "model_id": PINNED_MODEL_ID,
        "pinned_revision": PINNED_REVISION,
        "format": "onnx_fp32",
        "opset_version": 14,
        "license": "Apache-2.0",
        "max_sequence_length": 256,
        "pooling": "mean_pooling_with_attention_mask",
        "normalization": "l2_unit_norm",
        "embedding_dim": 384,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "sha256": checksums,
        "size_bytes": {
            fname: (args.out_dir / fname).stat().st_size
            for fname in checksums
        },
    }
    manifest_path = args.out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Wrote verified ONNX FP32 manifest to {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
