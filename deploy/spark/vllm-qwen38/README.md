# Qwen 3.8 Flash-Next FP4 / reviewed GB10 b12x runtime

This is the rollback profile for [Qwen4](../vllm-qwen4/README.md). Use
the matching pre-migration catalog, gateway and runner. Keep Qwen4 stopped.

The December 14 reference profile updates the November 5 FP4 deployment.
Use the launcher, staging manifest and transform from the same revision.
Do not run it alongside IQ4 or Nemotron. It uses the same local provider/model ID
and endpoint as IQ4; task images, saved connections and cloud approvals do not
change. Keep the exact stopped IQ4 container/image/weights and its service.

## Exact profile

| Setting | Value |
|---|---|
| Weights | `diffbot/Qwen3.8-Flash-Next-FP4-Local-DGX-Spark` |
| Revision | `38b78560cc7d4b91287c9d5bb49da728e16f46eb` |
| Runtime image | `eugr/spark-vllm-b12x@sha256:03a956544e9f9b4b7ba91690469fbe7848bdbef29a7d2e0f5788368467bb3595` |
| Provider / model | `spark-qwen` / `qwen3.8-flash-next` |
| Host endpoint | `127.0.0.1:30001`, never a public bind |
| Context / sequences | `262144` / `1` |
| GPU utilization / batch | `.76` / `8192` |
| Speculative drafts | MTP `4` |
| Cache precision | FP8 target KV / BF16 draft KV (not IQ4's Q8 KV) |
| MoE | Pinned recipe W4A16; `QP_MOE=0` because enabled path failed evaluation |
| Tail fold | `VLLM_N91_QGATE=1`, `VLLM_N91_KFOLD=0` |
| PLE | Pinned recipe NVMe/io_uring, overlap/async and 2000µs keepalive defaults |
| Container | `vllm-qwen38`, user UID/GID, private IPC, bridge network, all capabilities dropped, no-new-privileges |
| Memory / swap cap | `98g` / `98g` (no container swap allowance beyond RAM cap) |
| Service | `vllm-qwen38.service`, bounded startup, Docker restart unless-stopped |

The new draft head is in shard 15. The pinned upstream launcher enables
KFOLD, which imports a hook absent when QP_MOE is disabled. The reviewed
transform disables KFOLD while keeping QGATE enabled. Production uses
`--pull=never` and checks the model revision and configuration fingerprint
against the preserved Docker container.

All other kernel/patch settings are the immutable recipe defaults, including
MXFP8 head, English draft vocabulary, BF16 expert activations, tail checkpoints,
prefill bundles and vision support. See the pinned downloaded `recipe/serve/serve.sh`
for the full switches; this is community-patched software, not stock vLLM.
The original launcher hash is verified before deriving a loopback-only launcher.
Images/weights/patches must not be silently updated independently.

The live deployment uses dedicated revision-specific model and cache paths
shown below. The benchmark staging directory is independent of this release.
The November FP4 build (`b22d249d5`) has been removed from the reference
Spark. Restoring that build requires downloading and verifying the weights
again and recreating its container. The IQ4 recovery option remains available.

## Stage and install (does not switch models)

The following install commands are for a fresh service directory. For a live
FP4 upgrade stage the two Python files and runtime JSON separately, then
follow the migration procedure below. Do not overwrite the running service
files or an existing model directory during staging.

From the checked-out repository on the Spark, download/verify the pinned public
artifacts and exact image. This is about 102.27 GB plus images/caches; no user
content is sent to a model provider. Review licensing before downloading.

```bash
python3 evals/spark/stage_candidate.py --destination "$HOME/models/qwen38-fp4-38b78560c"
docker pull eugr/spark-vllm-b12x@sha256:03a956544e9f9b4b7ba91690469fbe7848bdbef29a7d2e0f5788368467bb3595
install -d -m 0700 "$HOME/vllm-qwen38" "$HOME/.cache/qwen38-fp4-38b78560c" "$HOME/.config/systemd/user"
install -m 0644 deploy/spark/vllm-qwen38/start.py evals/spark/prepare_trial.py "$HOME/vllm-qwen38/"
install -m 0644 deploy/spark/systemd/vllm-qwen38.service "$HOME/.config/systemd/user/"
systemctl --user daemon-reload
```

Create `~/vllm-qwen38/runtime.json` containing exactly these two absolute paths,
substituting your home directory (JSON does not expand `$HOME`):

```json
{"model_dir":"/home/YOUR_USER/models/qwen38-fp4-38b78560c","cache_dir":"/home/YOUR_USER/.cache/qwen38-fp4-38b78560c"}
```

### Upgrading an existing FP4 deployment

1. Stage into new model and cache directories. Verify the full receipt,
   upstream launcher hash, ARM64 digest and available space. Save the old
   `start.py`, `prepare_trial.py`, `runtime.json`, exact container ID and restart
   policy. Confirm the existing service passes its own `--check`.
2. Use the existing maintenance guard to check idle admission and hold it
   throughout the change. Arm an independent rollback handler first.
   Stop the service. Confirm the saved container ID is stopped, turn off
   its Docker restart policy and rename that container for rollback.
3. Install the new script pair and runtime JSON, then run the new
   `python3 ~/vllm-qwen38/start.py --check`. Start the same user service.
   Verify its new container label, mounts, loopback port, health,
   262,144-token context, generation, tools, image input and dashboard.
   Leave the service enabled and the previous container stopped.
4. To revert while the previous container, model and cache are retained,
   hold idle admission again. Stop the updated service, confirm
   the new container ID, disable its Docker restart and rename it out of the
   way. Restore the saved three files and old container name, verify its
   original ID, restore its restart policy and start the user service.
   Recheck health and generation before releasing admission.

### Preflight for a fresh installation

Previously verified model/cache directories may be reused; never overwrite
weights, compilation caches or trial evidence to hide a failed run. The starter
accepts no arbitrary environment flags and refuses a mismatched existing
production container. Changed settings require an explicit reviewed migration.
An existing matching container is started, never deleted/recreated implicitly.
Run `python3 ~/vllm-qwen38/start.py --check` before stopping IQ4; it verifies
configuration, pinned ARM64 image, launcher and container ownership without
starting or stopping anything. Missing-container errors are handled separately
from daemon/permission failures, which fail closed.
The Admin panel lists the FP4 service separately from retained IQ4/Nemotron;
restart requests are queued so a multi-minute model load does not become a
misleading 30-second HTTP timeout. A queued response is not a health confirmation.

## First activation from IQ4 and recovery to IQ4

First pass the [matched acceptance gates](../../../evals/spark/README.md), then
hold Prime's existing exclusive maintenance admission while verifying every
user/task/sandbox and model request is idle. Save the original container ID,
image ID and enabled-service state. Stop the **exact recorded IQ4 container**,
start `vllm-qwen38.service`, wait for `/health` and verify `/v1/models`, short
text/tools/images, memory, gateway and UI. Only after success disable
`llama-qwen38.service` (without removing it) and enable `vllm-qwen38.service`.
Use an independent failure/stop hook that stops the new service and starts the
exact recorded IQ4 container if any step fails. Never start both engines.

For rollback, use the same idle admission, stop and disable the FP4 service,
verify IQ4's recorded ID/image still match, start that container directly,
wait for health, then re-enable its existing service. Do not use its old
`start.sh` just to recover the retained container: that script recreates it.
An intentional future IQ4 service restart may recreate it from retained files.

The installer for the WebUI does not automatically download/switch inference
engines. This explicit stage/activation procedure is required. Neither service
changes grants, no-training approvals, data routing, or private user storage.
