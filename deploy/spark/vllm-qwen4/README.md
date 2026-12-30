# Qwen4 35B A3B FP8 on DGX Spark

This is the weight staging and vLLM rollback profile. The current Spark
serves these same model files through [TensorFold](../tensorfold-qwen4/README.md).
Keep only one of the two services enabled.

Prime uses one local, multimodal model for both orchestration and implementation.
Nemotron Decision stays offline.
See [effort selection and structured replies](../../../docs/model-routing.md).

## Pinned profile

| Component | Setting |
|---|---|
| Model | `Qwen/Qwen4-35B-A3B-FP8` at `96ea0a8503cae69ab63ba4710bce595e50d2998e` |
| Runtime | `vllm/vllm-openai@sha256:d835af2c76ac370346ada7d8e8e61152fbf0a401b03f7732be3039fb49951d67` for arm64 |
| Prime route | `spark-qwen/qwen4-fp8` |
| Service and container | `vllm-qwen4` |
| Port | `127.0.0.1:30001` to container port 8000 |
| Storage | `~/models/qwen4-fp8-96ea0a850` read-only at /model, `~/.cache/qwen4-fp8-96ea0a850` at /cache |
| Limits | 98 GiB combined RAM and swap limit, 8 GiB shared memory, one sequence, 262,144 input plus output tokens total, 8,192 output budget in Prime |
| Cache | Explicit 5.5 GiB FP8 KV pool, FP8 index cache, prefix caching. Startup reported 418,353 KV tokens. The single sequence cap still applies. |
| Speculation | Native MTP, three speculative tokens, shared index between iterations |
| Isolation | Run as owner UID/GID with all capabilities dropped, no new privileges, Hugging Face and Transformers offline, usage stats disabled |

[stage.py](stage.py) pins the file inventory, sizes and hashes. [start.py](start.py)
contains the exact Docker invocation. The reviewed revision includes custom
model code, so keep `--trust-remote-code` tied to the verified, read-only tree.
Use a private model directory. Keep a complete copy of the previous runtime
and its matching Prime configuration for rollback.

## Install and verify

Run from the repository root as the WebUI owner. Use an arm64 Spark with
Docker, GPU access, curl, Python 3 and a user systemd session. Reserve at
least 65 GiB of disk for the model in addition to Docker and compiler cache.
The WebUI installer does not fetch weights. The first command below stages
the service files. Stage once, then use `--check --full` to rehash a staged copy.

```bash
install -d -m 700 ~/vllm-qwen4
install -m 600 deploy/spark/vllm-qwen4/{stage,start}.py ~/vllm-qwen4/
docker pull vllm/vllm-openai@sha256:d835af2c76ac370346ada7d8e8e61152fbf0a401b03f7732be3039fb49951d67
python3 ~/vllm-qwen4/stage.py
python3 ~/vllm-qwen4/start.py --check --full
install -d ~/.config/systemd/user
install -m 644 deploy/spark/systemd/vllm-qwen4.service ~/.config/systemd/user/
systemctl --user daemon-reload
```

For an existing deployment, ensure every user's tasks and consoles are idle
and hold the existing maintenance guard throughout the switch. Back up the
dashboard, managed instructions, model gateway, runner, host catalog and
settings together. The guard under `evals/spark/maintenance_guard.py` expects
a healthy existing model and dashboard. It runs a supplied command under the
admission lock. A clean installation has no prior service to stop.

On a migrated Spark, disable the previous service and its Docker autostart
before enabling the new one. Use the actual old unit and container names.
The example applies to the December 14 FP4 deployment.

```bash
systemctl --user disable --now vllm-qwen38.service
docker update --restart=no vllm-qwen38
```

Keep IQ4 and Nemotron stopped. Then start and verify Qwen4.

```bash
systemctl --user enable --now vllm-qwen4.service
curl -fsS http://127.0.0.1:30001/v1/models
python3 deploy/spark/prime/validate-qwen-context.py
```

Startup waits for `qwen4-fp8` and the context limit. It checks for 15% host
RAM available during initialization. A successful check does not guarantee
that reserve under every workload. Inspect `docker logs --tail 50 vllm-qwen4`
and `journalctl --user -u vllm-qwen4` if readiness fails.

Follow the [Spark installation sequence](../README.md) to install the matching
dashboard, OpenShell runner and gateway. Migrate an existing catalog with
`python3 deploy/spark/prime/configure-qwen-only.py`. Check the model under
Settings, run the OpenShell smoke test with `validate-qwen-task.py` while idle
and confirm the dashboard can start and complete a task. A direct client
outside the gateway must use the new model ID. Never send private test data.

Existing task workspaces can retain an old managed routing section. While
admission is still held, check them after installing the protected template.
Use the configured task root if it differs from the default below.

```bash
sudo -u prime-runner python3 - "$HOME/prime-agent/tasks" < deploy/spark/prime/migrate-qwen4-policies.py
sudo -u prime-runner python3 - "$HOME/prime-agent/tasks" --apply < deploy/spark/prime/migrate-qwen4-policies.py
```

Only known earlier managed files qualify. This updates the routing section
and saves a private sibling backup. Review custom policies independently.

## Roll back the complete set

Under the same idle guard, disable and stop `vllm-qwen4.service`, then run
`docker update --restart=no vllm-qwen4`. Restore the paired catalog, settings,
dashboard, runner and gateway from the same backup. Restore the old container's
restart policy with `docker update --restart=unless-stopped vllm-qwen38` and
enable the [FP4 service](../vllm-qwen38/README.md) with
`systemctl --user enable --now vllm-qwen38.service`. Restart the gateway and
dashboard API, verify the old model ID and complete a local task before
reopening admission. If reactivating the preserved Qwen4 container later,
restore its restart policy to `unless-stopped` while stopped before preflight.
