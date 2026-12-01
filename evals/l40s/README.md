# Isolated L40S commissioning tests

The [December 1 results](RESULTS-2026-12-01.md) retain the current Spark model.

This harness evaluates an additional x86_64 L40S worker alongside the existing
Spark. It does not change Prime routing, restart the production model, install
an agent, open a public inference endpoint, or pool GPU memory across hosts.
Use synthetic fixtures; never copy chat histories, credentials or account data
into benchmark prompts. Results belong in the gitignored `results/` directory.

## Pinned candidate

- Model: [Qwen/Qwen3.8-27B-FP8](https://huggingface.co/Qwen/Qwen3.8-27B-FP8),
  revision `c3a462cc3d38cf351f3b26cbd763469eeb74ef81`.
- Runtime: [vLLM 0.34.0](https://github.com/vllm-project/vllm/releases/tag/v0.34.0),
  image `vllm/vllm-openai@sha256:20fdb089454afbb324efa4110a2c025ff7b27cc1a086e07aa580b18df8ad1ce1`.
- 32,768-token context, two sequences, 4,096-token prefill batches, BF16
  activations/default KV cache, FP8 checkpoint, 80% GPU memory target. No
  speculative decoding, no remote model code, no CPU weight offload.
- Automatic tools: `qwen3_coder`; reasoning parser: `qwen3`. Screens request
  low reasoning and temperature zero. Reasoning text is not persisted.
- Container uses the calling user's UID/GID, drops capabilities, enables
  no-new-privileges and mounts model files read-only. Port 30002 binds only to
  host loopback. This test endpoint has no user-authentication layer and must
  not be exposed to the LAN as a production service.

## Preparation and execution

On a dedicated test host, qualify the existing NVIDIA driver, Docker and
[NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html)
first. Use the appropriate official repositories for that OS. Do not copy the
Spark's ARM64/GB10 image onto an x86_64/Ada machine. Docker access is privileged;
use existing administrator access rather than granting it to arbitrary users.

1. Choose an existing filesystem and a private test directory, with room for
   the approximately 31 GB checkpoint, runtime image, caches and receipts.
   Do not format unassigned disks or change management networking for this test.
2. Run `python3 evals/l40s/stage_model.py --destination "$TEST_ROOT/model"`.
   It downloads a pinned public checkpoint without reading HF credentials,
   verifies file lengths and upstream LFS SHA-256 values, and records a manifest.
3. Pull the pinned image, then run
   `DOCKER_SUDO=1 bash evals/l40s/launch_candidate.sh "$TEST_ROOT"` if Docker
   needs the existing passwordless administrator access. Omit `DOCKER_SUDO`
   when Docker is already accessible. The launcher refuses an existing named
   container; it never replaces another service.
4. Wait for `http://127.0.0.1:30002/health` to succeed. Preserve startup logs,
   selected kernels, memory sizes, image ID, GPU/driver versions and dependency
   versions. A successful download alone is not runtime qualification.
5. Run the existing frozen [Spark screen](../spark/README.md), unchanged, with
   `--base-url http://127.0.0.1:30002 --model qwen3.8-27b-fp8`
   and `--engine-container prime-l40s-qwen27b`. Supply an immutable Python
   grader image ID; generated Python executes only in its restricted grader
   container, never on the host. The grader must work before interpreting
   coding scores. For this isolated host, wrap the command with
   `python3 evals/l40s/isolated_guard.py --lock "$TEST_ROOT/eval.lock" -- ...`.
   Hold the lease for the entire process tree in a bounded systemd unit.
   This lease is **not** a substitute for production admission controls.
6. On the Spark, use `evals/spark/maintenance_guard.py` and the existing
   all-user idle checks. If user work is active, defer the comparison. Do not
   stop a user's task to obtain a benchmark window.
7. Run `model_probe.py` under the appropriate guard, with the endpoint/model,
   synthetic `console-after.png` from `tool_probe.py`, and a fresh JSON output
   path. It measures three 512-token generations, two concurrent requests,
   30K marker recall, console vision and cancellation. A length-limited speed
   sample is not a completed application or a coding-quality pass.
8. Run trusted tool/media fixtures separately from the speed baseline. Use an
   isolated Python environment with `pip install -r evals/l40s/requirements-tools.txt`.
   Tested dependencies: CadQuery 2.8.0,
   faster-whisper 1.2.1, imageio-ffmpeg 0.8.2, Playwright 1.65.2, Pillow 13.0.0.
   Install Chromium through Playwright, and install `espeak-ng` from the OS
   repository for synthetic speech; `fontconfig` and a usable font are needed
   for burned-in captions. CTranslate2 4.9.1 uses CUDA 12 cuBLAS/cuDNN 9
   libraries plus PyAV 16.1.0 (PyAV 19 breaks this faster-whisper decoder).
   Tested cuBLAS 12.9.3.13 and cuDNN 9.28.1.4; set their isolated
   environment's library paths before launching
   `media_probe.py`. Preserve `pip freeze` rather than assuming future wheel
   compatibility. GPU helpers must fit alongside the inference allocation.
9. `gpu_probe.py` checks bounded CUDA copies and data integrity. `network_probe.py`
   transfers only synthetic bytes, three times in each direction, to one
   explicitly allowed peer. A temporary source-restricted firewall rule may
   be needed; remove it afterward. Use a disposable file for fio, never a raw
   disk. Record concurrent activity and whether figures are payload or total
   memory traffic.
10. Test idle restart and re-readiness of the **test container only**. Remove
    temporary listeners/rules/files, stop the test model after commissioning,
    and confirm the production container identity/start time and UI health
    are unchanged. Retain pinned artifacts and receipts for reproducibility.

## Test scope and promotion gates

The 100-case screen covers infrastructure/tool contracts, executable small
Python functions, CAD arithmetic, social-media constraints and portfolio
calculations. It is not 100 live end-to-end agent tasks. The console fixture
checks a local HTML5 canvas, not every iLO/iDRAC firmware. CAD kernel validity
and STEP round-trip do not establish physical fit. One clean synthetic speech
sample cannot establish real-world transcription quality. No social accounts,
brokerages or live BMC actions are involved.

Only route real work after a separate authenticated remote-worker integration
passes owner/project credential scoping, cancellation, restart/no-replay,
artifact ownership, network policy and task admission tests. Do not infer
production readiness from hardware smoke tests or select a model solely by
tokens/second. Keep holdout prompts/grades frozen; report exact-contract errors
and safety decisions separately without retroactively changing the score.

Run local harness checks with:

```sh
python3 -m unittest discover -s evals/l40s -p 'test_*.py'
python3 -m unittest discover -s evals/spark -p 'test_*.py'
```

`endpoint_probe.py` verifies malformed/oversized requests are rejected while health
remains good. `stress_probe.py` checks six queued arithmetic requests during AV1
encoding on the fixed isolated endpoint. `summarize.py` rejects incomplete or
mismatched screens and produces distributions without response bodies.

`context_pair.py` verifies two distinct 30K contexts concurrently.
`restart_probe.py` requires an exact test-container ID, checks idle state and
loopback binding, then tests outage/restart and a fresh answer. It must never
be pointed at a production container. These probes use bounded systemd jobs.

For the tested Linux tool environment, the relevant setup is:

```sh
python3 -m venv "$TEST_ROOT/tools-venv"
"$TEST_ROOT/tools-venv/bin/pip" install -r evals/l40s/requirements-tools.txt
"$TEST_ROOT/tools-venv/bin/playwright" install chromium
"$TEST_ROOT/tools-venv/bin/pip" check
python_site=$("$TEST_ROOT/tools-venv/bin/python" -c 'import sysconfig; print(sysconfig.get_path("purelib"))')
export LD_LIBRARY_PATH="$python_site/nvidia/cublas/lib:$python_site/nvidia/cudnn/lib"
"$TEST_ROOT/tools-venv/bin/python" evals/l40s/tool_probe.py --output "$TEST_ROOT/tool-results"
python3 evals/l40s/isolated_guard.py --lock "$TEST_ROOT/eval.lock" -- \
  "$TEST_ROOT/tools-venv/bin/python" evals/l40s/media_probe.py --output "$TEST_ROOT/media-results"
```

Wait until inference speed tests finish before running the media probe. The
synthetic speech model is downloaded from its pinned public revision on first
use; subsequent runs reuse it. The script never reads an HF access token.
