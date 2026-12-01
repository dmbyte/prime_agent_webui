#!/usr/bin/env bash
# Isolated commissioning endpoint, not a production installer.
set -euo pipefail
root=${1:?Usage: launch_candidate.sh ABSOLUTE_TEST_DIRECTORY}
[[ "$root" == /* && -d "$root/model" ]] || { echo 'An absolute staged model directory is required' >&2; exit 2; }
image='vllm/vllm-openai@sha256:20fdb089454afbb324efa4110a2c025ff7b27cc1a086e07aa580b18df8ad1ce1'
docker=(docker)
if [[ ${DOCKER_SUDO:-0} == 1 ]]; then docker=(sudo -n docker); fi
python3 - "$root" <<'PY'
import json,sys
from pathlib import Path
root=Path(sys.argv[1]);record=json.loads((root/'model-verification.json').read_text())
assert record['model']=='Qwen/Qwen3.8-27B-FP8'
assert record['revision']=='c3a462cc3d38cf351f3b26cbd763469eeb74ef81'
assert len(record['verified'])==79
assert all((root/'model'/row['file']).stat().st_size==row['bytes'] for row in record['verified'])
PY
mkdir -p "$root/runtime-cache"
exec "${docker[@]}" run -d --pull=never --name prime-l40s-qwen27b \
  --gpus all --runtime=nvidia --cap-drop ALL --security-opt no-new-privileges \
  --user "$(id -u):$(id -g)" --shm-size 4g -p 127.0.0.1:30002:8000 \
  -e HOME=/cache -e HF_HOME=/cache/huggingface -e VLLM_CACHE_ROOT=/cache/vllm \
  -e HF_HUB_OFFLINE=1 -v "$root/model:/model:ro" -v "$root/runtime-cache:/cache" \
  "$image" /model --served-model-name qwen3.8-27b-fp8 \
  --max-model-len 32768 --max-num-seqs 2 --max-num-batched-tokens 4096 \
  --gpu-memory-utilization 0.80 --dtype bfloat16 \
  --enable-auto-tool-choice --tool-call-parser qwen3_coder --reasoning-parser qwen3 \
  --host 0.0.0.0 --port 8000
