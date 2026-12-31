# Qwen4 on TensorFold for one DGX Spark

Prime and OpenShell keep their existing catalog, permissions, users and gateway.
One TensorFold process serves `spark-qwen/qwen4-fp8` at
`http://127.0.0.1:30001/v1`. Stop competing model services before starting it.
The [launcher](start.py), [environment](runtime.env) and
[systemd unit](../systemd/tensorfold-qwen4.service) define the deployed options.

| Parameter | Deployed value |
|---|---|
| Engine | TensorFold native 1.3.8, MiaAI-Lab source revision `9d5ad0d9143afea23876a37e557eddc2b4670fc4` |
| Checkpoint | Qwen4 35B A3B FP8 revision `96ea0a8503cae69ab63ba4710bce595e50d2998e`, repacked at load |
| Drafter | RadixArk DFlash2 revision `162f0a55c9d0649a91eaf7d4514df15f6c5c95c8`, tap 6, observed block 8 |
| Context | 524,288 tokens including output, FP8 KV, 8,192 default output, two execution slots |
| Prompt reuse | 16 GiB shared capacity, process-local per-owner cache salt on Prime chat requests |
| Generation defaults | Thinking on, temperature 0.6, top-p 0.95, top-k 20, vision enabled up to 50 images |
| Memory | 98 GiB container limit including swap, 8 GiB shared memory, 24 GiB engine reserve, startup check for 15% available host RAM |
| Service | Loopback port 30001 mapped to container port 8000, unprivileged user, all capabilities dropped, read-only model mounts, systemd restarts the foreground container |

## Stage

Install the Prime dashboard, model gateway and OpenShell from the same tree.
Use the Spark owner's account and the [vLLM staging instructions](../vllm-qwen4/README.md)
to prepare the verified model, launcher, Python stage module and rollback unit.
Existing installations can reuse those files. Keep the original container
available. The WebUI installer does not automatically change the model.

Run these commands on arm64 from the repository root. Building downloads the
pinned sources, Zig, CUDA image dependencies, vision libraries, grammar runtime
and DFlash2. Review the [build script](build.sh) first. Build in a maintenance
window on a thermally constrained Spark. The local image ID depends on the
build environment. The launcher uses that exact image without pulling updates.

```bash
install -d -m700 ~/tensorfold-qwen4
install -m600 deploy/spark/tensorfold-qwen4/{runtime.env,start.py} ~/tensorfold-qwen4/
bash deploy/spark/tensorfold-qwen4/build.sh
install -d ~/.config/systemd/user
install -m644 deploy/spark/systemd/tensorfold-qwen4.service ~/.config/systemd/user/
systemctl --user daemon-reload
python3 ~/tensorfold-qwen4/start.py --check --full
```

The tokenizer view holds verified metadata and empty placeholders for the
read-only shard mounts. Keep `~/vllm-qwen4/stage.py` and the staged Qwen directory.
Back up the current dashboard, gateway, service definitions and settings before
upgrading. Ensure the owner's user manager runs at boot.

## Switch and validate

Use the existing maintenance lock throughout the switch. For an existing
healthy vLLM installation run the commands in a script through
`python3 evals/spark/maintenance_guard.py -- bash /path/to/switch.sh`.
The guard rejects active jobs, consoles, model requests and incomplete metrics.
Ensure no new tasks can start until the smoke tests pass. On a fresh machine
prepare the vLLM service and check the Prime dashboard first. These commands
assume the updated gateway and dashboard files have already been installed.

```bash
set -euo pipefail
systemctl --user disable --now vllm-qwen4
systemctl --user enable --now tensorfold-qwen4
sudo install -d /etc/systemd/system/prime-model-gateway.service.d
printf '[Service]\nEnvironment=PRIME_TENSORFOLD=1\n' | sudo tee /etc/systemd/system/prime-model-gateway.service.d/tensorfold.conf >/dev/null
sudo systemctl daemon-reload
sudo systemctl restart prime-model-gateway
systemctl --user restart prime-dashboard-api
python3 ~/tensorfold-qwen4/start.py --ready
curl -fsS http://127.0.0.1:30001/v1/models
curl -fsS http://127.0.0.1:30001/metrics | grep '^tensorfold:num_requests'
curl -fsS http://127.0.0.1:30001/metrics | grep '^tensorfold:lanes 2$'
PYTHONPATH="$HOME/prime-dgx-dashboard" python3 evals/spark/qwen4_tool_probe.py
```

Check that Admin shows `tensorfold-qwen4`, that real tool turns complete and that
a mismatched lookup produces a correction without a second action. The model
gateway restricts the TensorFold API to model listing and chat completions,
replaces client-supplied cache salts and checks prior-only replies before
forwarding any text or streaming frames. Explicit prior-only requests can lose
tool availability. Ordinary fresh actions remain available under existing
permissions. The rule recognizes common English requests and is not a general
authorization or personal-data filter. Only local model routing changes.
Keep the native port inaccessible outside the host. Trusted processes on the
host can still call it directly.

A change in cache salt invalidates reuse after a gateway restart. Background
prompt preparation can briefly keep the engine busy after replies. Wait for
both gauges to return to zero before another maintenance operation.

## Adjust concurrency

`SLOTS = 2` in the launcher sets `--parallel 2`. Startup checks the live
`tensorfold:lanes` gauge along with the model, context and image. Both slots
share GPU time and memory. `CONTEXT = 524288` sets the per-request total
and the startup check. At this setting TensorFold reports 7.80 GiB for
the first window and 7.68 GiB for the second. The separate 16 GiB prompt
cache is unchanged. Cold requests can queue during prompt processing.
Any eligible request can use either slot.

On December 31, two simultaneous synthetic requests each sent 510,053
input tokens directly to the local server with separate cache salts.
Both recovered their own starting label and stopped after six output
tokens. The second waited 106 seconds and both finished in 214 seconds.
Minimum available host RAM was 48.3 GiB. The hottest system sensor
reached 84.5 °C. This checks memory and simple recall on repetitive input.
It does not establish performance on two long tool sessions.

On an already running TensorFold installation, use the same maintenance
guard as above. Save the previous launcher, install the new launcher, run
`python3 ~/tensorfold-qwen4/start.py --check`, then run
`systemctl --user restart tensorfold-qwen4`. Verify the lane count and test
the gateway before releasing the guard. To return to one slot, restore the
previous launcher or set `SLOTS = 1`, restart under the guard and confirm
`tensorfold:lanes 1`. The image, weights and gateway do not need to change.
Before rolling back to a smaller window, reduce both context settings in
[Hermes](../../hermes/README.md#long-conversations-on-the-spark) to the
restored limit. Prime already uses a 262,144-token client budget.
See the [slot comparison](../../../evals/spark/README.md#tensorfold-slot-comparison)
for the timing and temperature probes.

## Roll back

While admission is held, stop the TensorFold service, disable its gateway
override, then bring back the verified vLLM unit. If an interrupted switch
has no working model endpoint, retain the lock and recover inside that same
maintenance session. Keep the two services mutually exclusive.

```bash
systemctl --user disable --now tensorfold-qwen4
sudo mv /etc/systemd/system/prime-model-gateway.service.d/tensorfold.conf /etc/systemd/system/prime-model-gateway.service.d/tensorfold.conf.disabled
sudo systemctl daemon-reload
systemctl --user enable --now vllm-qwen4
sudo systemctl restart prime-model-gateway
systemctl --user restart prime-dashboard-api
python3 ~/vllm-qwen4/start.py --check
curl -fsS http://127.0.0.1:30001/v1/models
```

For a full software rollback restore the matching backup of the dashboard and
gateway too. This operation has no reason to delete chats, accounts, model
weights or credentials.
