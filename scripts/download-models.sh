#!/usr/bin/env bash
# Generated from src/lib/models/registry.data.ts by scripts/gen-model-registry.mts. Do not edit by hand.
# Fetches the PRIMARY model of each mode that has a repository. Read each model's licence before use (docs/MODEL_REGISTRY.md).
set -euo pipefail
if ! command -v huggingface-cli >/dev/null 2>&1; then echo "install huggingface_hub first: pip install -U huggingface_hub" >&2; exit 1; fi
echo "== TRELLIS.2-4B (MIT, 24 GB, commercial-safe: yes)"
huggingface-cli download microsoft/TRELLIS.2-4B
echo "== LTX-2.x (LTX-2.x Community License Agreement, 32 GB, commercial-safe: no)"
huggingface-cli download Lightricks/LTX-2
echo "== ACE-Step 1.5 (MIT, 4 GB, commercial-safe: yes)"
huggingface-cli download ACE-Step/ACE-Step-1.5
echo "== Qwen-Image (Apache-2.0, VRAM not verified, commercial-safe: no)"
huggingface-cli download Qwen/Qwen-Image
echo "== Qwen3.6 (Apache-2.0 for the open tiers (per the product spec), VRAM not verified, commercial-safe: no)"
huggingface-cli download Qwen/Qwen3.6
echo "checksums are not recorded yet: add sha256 values after reading each model card"
