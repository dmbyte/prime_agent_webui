# Prime Agent WebUI

Prime Agent WebUI is a private, multi-user browser interface for
[Prime Agent](https://github.com/PrimeIntellect-ai/prime-agent). It adds durable
conversations, live progress and steering, file uploads, model/provider controls,
usage and spend summaries, Spark telemetry, administrative user management, and
release-aware updates.

The **`main` branch now uses the Qwen-only configuration**, promoted from
`only-qwen38flash`. Qwen 3.8 Flash-Next handles both routine orchestration and
implementation using adaptive reasoning effort on one resident model. Nemotron
is disabled and retained for rollback on migrated systems. The former branch
remains available; existing release tags are unchanged. `main` includes changes
after `v0.5.47`; promoting the branch does not publish a new release.

**Reference deployment, November 5:** FP4 on the pinned GB10/b12x runtime is now
the default, with 256K context. IQ4_XS/Q8 and Nemotron are stopped and retained.
See the [exact FP4 installation/rollback profile](deploy/spark/vllm-qwen38/README.md).

![Prime Agent WebUI sample](docs/prime-webui-sample.jpg)

> The screenshot contains synthetic sample data. No user conversations or
> credentials are included.

## Repository scope

This repository contains only the files needed to install, operate, validate,
and update Prime Agent WebUI and its service helpers. Production conversations,
system history, private operating notes, CAD projects, and locally refined agent
skills belong outside the repository and are excluded from version control.

The optional [Spark model evaluation harness](evals/spark/README.md) compares
synthetic workload contracts before changing inference engines. Its pinned FP4
profile is installed separately: installing the WebUI does not download it,
switch models, reduce context, or change provider/privacy settings.
The broker-aware acceptance test also checks completed coding work, approved
console actions with lost-reply recovery, retained screenshots and image reading.
A faster failed task is not a promotion pass; existing v1 failures remain recorded.
The separate [L40S commissioning harness](evals/l40s/README.md) tests an optional
x86 GPU worker, including model contracts, browser/CAD tools and local media
processing. It does not install a production worker route or change Spark inference.

The [workflow adapters](docs/workflow-adapters.md) add retained coding build/test
results, artifact hashes, LAN previews, and read-only BMC boot/media evidence with
exact-approved console steps. A separate opt-in
[BMC installation connection](docs/bmc-installation-controls.md) adds ISO mount/eject,
one-time optical boot and readback-gated graceful restart/power-on. Every change
needs its own owner approval; read-only connections gain no write access. This is
not automatic OS installation or evidence of vendor-wide hardware compatibility.
The November 5 reference deployment enables `PRIME_CONNECTION_BMC_WRITES_ENABLED=1`
on auth/API/broker, with a broker-only protected target-lock directory. Fresh
installations default to off; no credentials, target grants or approvals are
created by activation. See the linked guide for exact service settings.

[HTML5 console compatibility](docs/bmc-console-compatibility.md) covers reviewed
iLO, iDRAC, Supermicro, Lenovo and generic layouts, including popup/frame and
canvas/video consoles. Unsupported layouts produce retained diagnostics. Live
firmware coverage is not universal; saved-target and exact-input approval rules
remain in force, and legacy discovery does not enable OEM media/power writes.

The [reliable task core](docs/reliable-tasks.md) verifies API sessions even on
loopback, saves requests before runner startup, checkpoints tool-step status and
retains failure reports across API restarts without automatically replaying
actions. Domain-specific workflow adapters remain a separate next stage.

## Why one Qwen model instead of two local models?

The previous deployment split routine orchestration onto Nemotron 3.5 Lightning
and implementation/visual work onto Qwen. Both engines competed for the Spark's
shared memory. This branch uses the **same Qwen weights** for both roles:
WebUI **Auto · agent chooses** starts low, then lets Prime choose the effort and
approved model for bounded subtasks. Coding no longer automatically means
extra-high: medium is available. Qwen's native high aliases `xhigh`; this is not
a second model instance. See [adaptive routing and cloud approval](docs/model-routing.md).

| Area | Previous dual-model configuration | This Qwen-only configuration |
|---|---|---|
| Resident local inference engines | Nemotron and Qwen | Qwen only; Nemotron artifacts retained for rollback |
| Qwen context budget | 98,304 tokens in one slot | 262,144 tokens in one slot: about 2.67× the budget |
| Qwen K/V cache | Q4 | FP8 target / BF16 draft with FP4 weights; IQ4_XS/Q8 retained for rollback |
| Routine vs complex work | Model selection and inter-model handoff | Agent-selected low/medium/extra-high local effort; approved cloud delegation |
| Nontrivial code | Must route away from Nemotron to Qwen | Qwen is the local default; approved external models may also implement code |
| Local concurrency | Separate engines can execute different work concurrently | One model slot; requests share/queue for that slot |

The practical advantages are:

- **More memory for Qwen and tools.** Removing the second resident engine makes
  room for the larger context and KV allocation while retaining a tested system-memory
  reserve. This is one engine's cache, not a cache shared between models.
- **More conversation and source material before compaction.** The larger Qwen
  budget helps longer coding, browser and console workflows. The total includes
  prompt **and** output; Prime still reserves 8,192 output tokens and compacts
  long histories. It is not unlimited task memory.
- **A tested serving profile.** FP4 weights, FP8 target KV and BF16 draft KV are
  distinct choices. They are not the same as IQ4_XS weights with Q8 KV; the latter
  remains available for rollback. Lower weight precision alone is not evidence
  of better speed or accuracy.
- **Fewer inter-model handoffs and running inference services.** Routine and
  coding tasks use the same local provider and model behavior. Explicit cloud
  routes and bounded high-effort child tasks remain available, but a second local
  engine no longer needs to be kept running for orchestration.
- **Effort matched to the task.** Low effort can reduce time spent generating
  reasoning on simple requests; the agent selects medium or extra-high effort
  for bounded work when justified by difficulty and verification needs.
  Effort is not a hard time/token cap or a guarantee of correctness.

### What the tests establish—and what they do not

The November 5 broker-aware FP4 trials completed in **145.64 and 101.46 seconds**,
passing coding, one approved console action with lost-reply reconciliation,
retained captures, truthful final reports and both direct-image checks. Their
task memory minima were **23.92 and 23.63 GiB available**. The matched corrected
IQ4 run passed the underlying work/image checks but ended without a final report
at 301.65 seconds. These small synthetic samples support a guarded deployment,
not a general accuracy guarantee or long-running soak claim. See the
[complete comparison and limitations](evals/spark/README.md).

Earlier **IQ4 rollback-profile** measurements: a **249,943-token** chat recovered an early marker
correctly, with **36.12 GiB minimum available RAM** during that test. Short
synthetic arithmetic measured about **40–41 decode tokens/s**; near the context
limit it measured **12.38 tokens/s**, with approximately **871 seconds total**
including prompt processing. A later prompt-switch check reached a minimum of
**35.62 GiB available (29.28%)**, still above the configured 15% reserve.

These are recorded single-slot results, **not a controlled speed or accuracy
comparison against the dual-model setup**. Larger context costs latency;
disabling Nemotron does not itself make every Qwen token faster. One engine
also removes the independent second inference slot and makes Qwen a single
local-model dependency. Keep the dual-model configuration as a deliberate
rollback option if independent local concurrency matters more than Qwen's larger
context. Do not re-enable both at the enlarged settings without revalidating RAM.

## What this branch includes

- Qwen local defaults, agent-selected subtask effort and 256K context; the FP4
  runtime uses FP8 target/BF16 draft KV, with the former IQ4/Q8 runtime retained.
- Account-bound, expiring no-training approval for external Codex inference;
  configured credentials alone do not permit private task routing.
- A read-only console viewer for browser/KVM/SOL observations, and renewable
  task deadlines with an explicit **Extend 30 minutes** prompt.
- Managed LAN ISO/file and application hosting with external-to-container URLs,
  task/project discovery, expiry and restart recovery.

- Dedicated WebUI passwords with `admin`, `power_user`, and `user` roles; Linux
  passwords and PAM are not used.
- Private HTTPS through Nginx, secure cookies, CSRF/origin enforcement, rate and
  connection limits, LAN/VPN source restrictions, and durable login sessions
  with a 30-day idle window and 180-day maximum lifetime.
- Native Prime RPC conversations with immediate message echo, safe live progress,
  `/steer`, `/follow-up`, and explicit stop.
- Account-scoped collapsible projects and chats in the sidebar, with shared
  project instructions and uploaded sources, inherited conversation-control
  defaults, pinning, boxed `...` chat actions, and visible promotion of existing
  chats into new or existing projects.
- Persistent sandbox, tool, egress, proposal, local-path, and security-prompt
  controls directly below the conversation header; saved chats retain their own
  overrides. **Always allow for this chat/project** suppresses repeated prompts
  only while the requested policy exactly matches that saved scope.
- Configured-provider discovery, write-only credential forms, model selection,
  effort control, and provider/model token and spend roll-ups.
- One-second CPU, GPU, memory, power, and temperature sparklines at the top of
  the sidebar, with large value watermarks and an expanded live hover view.
  Hovering or keyboard-focusing the memory graph also shows used and
  free/available RAM amounts (`G` denotes GiB in the narrow card).
- Recoverable conversation deletion, isolated ownership metadata, uploads,
  activity logs, and administrative user lifecycle management.
- Production OpenShell per-task execution under a dedicated service identity,
  six immutable Docker profile images, isolated per-user storage, a
  credential/model gateway, four role-controlled network modes, and enforced
  resource limits.

## Supported systems

The WebUI and cloud/remote-model workflow supports current systemd-based members
of these families:

| Family | Examples | Package manager | Notes |
|---|---|---|---|
| Debian | Ubuntu 22.04/24.04, Debian 12 | `apt` | Primary and most-tested path. NVIDIA DGX Spark uses Ubuntu 24.04. |
| Red Hat | RHEL 9/10, Rocky, AlmaLinux, CentOS Stream, Fedora | `dnf`/`yum` | Enable the appropriate BaseOS/AppStream repositories. |
| SUSE | SLES 15, openSUSE Leap/Tumbleweed | `zypper` | The WebUI works; NVIDIA's DGX Spark local-model recipes are Ubuntu-specific. Package names can vary by service pack. |

Requirements: x86-64 or ARM64 Linux, systemd with user services, Python 3.10+,
Nginx, OpenSSL, curl, Git, sudo access during installation, and a private LAN or
VPN address. A local GPU is optional when cloud or remote OpenAI-compatible
providers are used.

## Quick installation

Clone `main` and run the installer as the account that should own Prime:

```bash
git clone --branch main --single-branch https://github.com/dmbyte/prime_agent_webui.git
cd prime_agent_webui
./install.sh --bind-address 192.168.1.50 --server-name prime.example.lan
```

For a private repository, authenticate Git or GitHub CLI before cloning. A
source archive can be used instead; preserve the repository directory layout.

This installs the base WebUI, not the local model weights or GPU runtime.
Continue with [the Spark setup](#dgx-spark-openshell-and-local-models) for local
Qwen and OpenShell. Do not use the release-only WebUI update button to track
this branch; see [branch updates](#updating).

Do **not** run `install.sh` as root. It asks for sudo only for OS packages,
private TLS, Nginx, and persistent user-service login. It then prompts for the
initial WebUI password; use at least 12 characters.

### Set the WebUI password

Prime WebUI does **not** authenticate with PAM, `/etc/shadow`, or a Linux account
password. The installer creates a separate salted password record and normally
runs the password tool automatically. The initial WebUI username defaults to the
name of the non-root account that ran the installer, but that name is only a
WebUI identifier—it does not enable system-account authentication.

If installation used `--skip-password`, or to rotate the password later, run
the installed tool as the WebUI owner without `sudo`:

```bash
~/.local/bin/prime-web-password
systemctl --user restart prime-auth.service
```

Enter and confirm a password of at least 12 characters at the masked prompts.
The tool stores only a salted scrypt record in
`~/.config/prime-agent/web-auth.json` with mode `0600`; it does not read or
change the Linux password. Then sign in at `https://ADDRESS:8443` using the
displayed WebUI username and the password you just set.

The installer deliberately does not modify the firewall. When it finishes, open
`https://ADDRESS:8443`, download `prime-webui-ca.crt`, and install that private CA
on each trusted client.

Useful options:

```text
--bind-address ADDRESS  Explicit private LAN/VPN address
--server-name NAME      Private DNS name for the certificate
--port PORT             HTTPS port; default 8443
--skip-packages         Packages are already installed
--skip-prime            Prime Agent is already installed
--skip-password         Set the password later with prime-web-password
```

## Distribution-specific preparation

The installer normally installs these automatically. Use the commands below when
you prefer to manage packages yourself, then add `--skip-packages`.

### Ubuntu and Debian

```bash
sudo apt-get update
sudo apt-get install -y nginx openssl python3 curl git
```

DGX Spark local Qwen hosting additionally requires NVIDIA's supported
Ubuntu image, driver/container stack, Docker, and the chosen pinned model artifacts. See
[the Spark deployment guide](deploy/spark/README.md); do not apply those GPU
steps to ordinary Ubuntu/Debian hosts.

### RHEL, Rocky, AlmaLinux, CentOS Stream, and Fedora

```bash
sudo dnf install -y nginx openssl python3 curl git policycoreutils-python-utils
```

On a minimal RHEL-compatible installation, enable the vendor-supported
BaseOS/AppStream repositories first.

When SELinux is enforcing, the installer enables `httpd_can_network_connect` so
Nginx can reach the loopback authentication and API services. This is not needed
on Debian-family systems.

### SLES and openSUSE

```bash
sudo zypper --non-interactive install nginx openssl python3 curl git
```

On SLES, enable the Server Applications and Containers modules appropriate to
your service pack. If a package uses a service-pack-specific name, install its
equivalent and use `--skip-packages`. DGX Spark's local GPU recipes are not
supported on SLES; use cloud or a remote OpenAI-compatible inference endpoint.

### DGX Spark OpenShell and local models

Use `main` for this profile; the `v0.5.47` tag still has the earlier
dual-model defaults. No published release tag has been moved. New installations
do not need Nemotron; existing installations retain its files for rollback.

The current Spark recipe runs Prime tasks inside NVIDIA OpenShell with
Qwen 3.8 Flash-Next as the default local model on a loopback-only endpoint.
Nemotron 3.5 Lightning is retained but disabled to free memory for Qwen's
256K context and KV allocation. Install the base WebUI first, then apply the model and
OpenShell pieces. On Ubuntu 24.04 DGX Spark systems, the extra host
prerequisites are Docker 28 or newer, `jq`, `acl`, and `rsync`.

For the FP4 reference profile, follow the [pinned runtime installation and
rollback guide](deploy/spark/vllm-qwen38/README.md). It documents the weight/image
revision, all changed switches, explicit staging, read-only preflight, idle-time
activation, startup health and rollback. It uses port 30001 and the same Prime
catalog below. Never start FP4 alongside IQ4 or Nemotron.

<details>
<summary>Retained IQ4_XS installation and older dual-model migration</summary>

This is an alternative/rollback recipe, not a second engine to start alongside FP4.
Before building IQ4 Qwen, stage all three IQ4_XS GGUF shards, the vision projector
and the shared-Q8 MTP head on NVMe. The build script also requires a clean,
pre-existing reviewed llama.cpp checkout at its pinned revision; it does not
clone that checkout or download weights. These external artifacts are not
distributed by this repository. See the [Qwen build prerequisites](deploy/spark/llama-qwen38/README.md#build-and-install)
before running the commands. Ordinary disk swap is not a substitute for the
model-specific NVMe PLE loading path.

Fresh installations: install Qwen 3.8 Flash-Next on port 30001. Existing
dual-model installations must use the migration below instead of starting
the enlarged Qwen configuration with Nemotron still running:

```bash
deploy/spark/llama-qwen38/build-image.sh
install -d ~/llama-qwen38
cp deploy/spark/llama-qwen38/llama.env.template ~/llama-qwen38/llama.env
# Set MODEL_DIR in llama.env to your staged model directory before continuing.
cp deploy/spark/llama-qwen38/start.sh ~/llama-qwen38/start.sh
install -m 0644 deploy/spark/systemd/llama-qwen38.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now llama-qwen38.service
curl -fsS http://127.0.0.1:30001/v1/models
```

Edit `~/llama-qwen38/llama.env` if the Qwen GGUF, multimodal projector, or MTP
draft files live outside the default model directory. Qwen 3.8 is the supported
Qwen runtime for this branch.

For an existing dual-model installation, stop and disable Nemotron **without
deleting it**, and disable Docker's independent restart policy before restarting
Qwen with the updated environment. Back up `~/llama-qwen38/llama.env` and `start.sh` first;
preserve custom model paths when changing `CONTEXT_SIZE=262144`, both cache types
to `q8_0`, and `REASONING_EFFORT=low`. Install the updated `start.sh` as well.

```bash
systemctl --user disable --now vllm-nemotron35.service
docker update --restart=no vllm-nemotron35
systemctl --user restart llama-qwen38.service
python3 deploy/spark/prime/configure-qwen-only.py
```

The migration backs up existing model/settings files and preserves unrelated
providers and existing manual chat effort choices. Do not overwrite an existing
installation's settings with the fresh-install copies below. Refresh OpenShell's
protected runner and dashboard using the installer/update workflow. No model
weights, stopped containers, or conversations are deleted. To roll back, first
restore the saved Qwen environment/start script and restart Qwen; then restore
Prime settings, enable Nemotron and its Docker restart policy. Do not simply
start both engines at the enlarged context without checking the 15% RAM reserve.

</details>

For a **fresh installation only**, install the local model catalog/defaults:

```bash
install -m 0600 deploy/spark/prime/models.json ~/.prime/agent/models.json
install -m 0600 deploy/spark/prime/settings.json ~/.prime/agent/settings.json
```

For an existing installation use `configure-qwen-only.py` above instead, to
preserve unrelated providers and settings. Then, for either installation path,
install OpenShell and skills while tasks/KVM/hosting services are stopped:

```bash
deploy/spark/openshell/install.sh
deploy/spark/prime/install-skills.sh
systemctl --user restart prime-dashboard-api.service
deploy/spark/prime/validate.sh
```

The OpenShell installer uses the pinned ARM64 package, validates the published
checksum, provisions `prime-runner`, installs the model gateway and task broker,
copies existing owner state into protected runner storage, builds the approved
Docker runtime images, provisions per-user volumes, and restarts the local
gateway. It installs the reviewed BMC and hosting skills; the following skill installer
pins the official NVIDIA catalog at commit
`fd9f1466ff8a39178e488981e8b5118709392949`. See the component guides for details:
[Nemotron](deploy/spark/vllm-nemotron35/README.md),
[Qwen FP4](deploy/spark/vllm-qwen38/README.md),
[retained Qwen IQ4](deploy/spark/llama-qwen38/README.md), and
[OpenShell](deploy/spark/openshell/README.md).

### Deployed DGX Spark configuration

The tracked Spark recipe is intentionally explicit. A default deployment uses
these concrete parameters unless you edit the copied files under your home
directory before starting the services.

<details>
<summary>Retained Nemotron configuration — rollback reference, not active</summary>

This records the older co-resident configuration, not a recommendation to start
Nemotron alongside the current enlarged Qwen profile.

Source files:
`deploy/spark/vllm-nemotron35/vllm.env.template`,
`deploy/spark/vllm-nemotron35/start.sh`, and
`deploy/spark/systemd/vllm-nemotron35.service`.

| Setting | Deployed value |
|---|---|
| Container image | `vllm/vllm-openai:v0.27.1-aarch64-cu129-ubuntu2404` |
| Model | `nvidia/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-NVFP4` |
| DSpark draft model | `nvidia/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-NVFP4-DSpark` |
| Served name | `nemotron-3.5-lightning` |
| Listener | `127.0.0.1:30000` |
| Context cap | `MAX_MODEL_LEN=262144` |
| GPU memory target | `GPU_MEMORY_UTILIZATION=0.30` |
| Explicit KV cache | `KV_CACHE_MEMORY_BYTES=2G` |
| Parallel sequences | `MAX_NUM_SEQS=2` |
| Speculation | `SPEC_TOKENS=3`, `--spec-method dspark` |
| Container memory | `--memory=68g`, `--memory-swap=80g`, `--shm-size=24g` |

In the previous validation, vLLM reported 505,783 cache tokens from the fixed 2 GiB
FP8 KV pool. One 262,144-token request leaves 243,639 cache tokens for other
work, but two full-length requests (524,288 tokens) still cannot run
concurrently. The two-sequence scheduler can serve a second shorter request.
The context limit includes prompt and generated tokens. A 30% GPU
startup target was required in that earlier co-resident configuration; its
35% target failed the then-current startup free-memory check. This is historical
evidence, not a validation against today's enlarged Qwen cache.

The vLLM command line includes:

```text
--moe-backend marlin
--kv-cache-dtype fp8
--enable-prefix-caching
--spec-method dspark
--spec-model nvidia/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-NVFP4-DSpark
--spec-tokens 3
--mamba-backend flashinfer
--mamba-cache-mode align
--reasoning-parser nemotron_v3
--tool-call-parser qwen3_coder
--enable-auto-tool-choice
--max-model-len 262144
--gpu-memory-utilization 0.30
--kv-cache-memory-bytes 2G
--max-num-seqs 2
--served-model-name nemotron-3.5-lightning
```

</details>

#### Qwen 3.8 Flash-Next FP4 service

The reviewed FP4 runtime is `vllm-qwen38.service`, with container `vllm-qwen38`.
The [complete configuration and installation guide](deploy/spark/vllm-qwen38/README.md)
pins the exact image/weight revision and upstream defaults. Changed parameters:

```text
PORT=30001                       # host bind: 127.0.0.1 only
MAX_MODEL_LEN=262144
MAX_NUM_SEQS=1
GPU_MEMORY_UTILIZATION=0.76
MAX_NUM_BATCHED_TOKENS=8192
MTP_TOKENS=4
QP_MOE=0
--memory=98g --memory-swap=98g
--ipc private --network bridge
--cap-drop=ALL --security-opt=no-new-privileges
```

Target KV is FP8; draft KV is BF16. PLE stays on NVMe using the pinned recipe's
io_uring, async/overlap and keepalive settings. Low/medium/high effort selection
and protected cloud routing remain unchanged. Admin restart requests are queued;
an accepted request does not mean the multi-minute startup is already healthy.

<details>
<summary>Retained IQ4_XS/Q8 service — rollback reference, not active with FP4</summary>

#### Qwen IQ4_XS service

Source files:
`deploy/spark/llama-qwen38/llama.env.template`,
`deploy/spark/llama-qwen38/start.sh`, and
`deploy/spark/systemd/llama-qwen38.service`.

| Setting | Deployed value |
|---|---|
| Container image | `local/llama-qwen38-mtp:560abb66` |
| Model directory | `/home/dbyte/models/qwen38-flash-next-ud-iq4-xs` |
| Main GGUF | `UD-IQ4_XS/Qwen3.8-Flash-Next-UD-IQ4_XS-00001-of-00003.gguf` |
| Vision projector | `mmproj-F16.gguf` |
| MTP draft head | `MTP/mtp-Qwen3.8-Flash-Next-shared-Q8_0.gguf` |
| Served name | `qwen3.8-flash-next` |
| Listener | `127.0.0.1:30001` |
| Context slot | `CONTEXT_SIZE=262144` |
| Parallel slots | `PARALLEL=1` |
| GPU layers | `GPU_LAYERS=999` and `SPEC_DRAFT_GPU_LAYERS=999` |
| KV cache | `CACHE_TYPE_K=q8_0`, `CACHE_TYPE_V=q8_0` |
| Default effort | `REASONING_EFFORT=low`; per-request high maps to `xhigh` |
| Batching | `BATCH_SIZE=2048`, `UBATCH_SIZE=512` |
| PLE loading | `--load-mode mmap`, `LAZY_MODE=on-direct` |
| Speculation | `SPEC_DRAFT_MAX_TOKENS=2`, `SPEC_DRAFT_P_MIN=0.0` |
| Container memory | `--memory=88g`, `--memory-swap=88g` |

The llama.cpp server command line includes:

```text
--model /models/UD-IQ4_XS/Qwen3.8-Flash-Next-UD-IQ4_XS-00001-of-00003.gguf
--mmproj /models/mmproj-F16.gguf
--model-draft /models/MTP/mtp-Qwen3.8-Flash-Next-shared-Q8_0.gguf
--spec-type draft-mtp
--spec-draft-ngl 999
--spec-draft-n-max 2
--spec-draft-p-min 0.0
--alias qwen3.8-flash-next
--ctx-size 262144
--parallel 1
--gpu-layers 999
--flash-attn on
--cache-type-k q8_0
--cache-type-v q8_0
--batch-size 2048
--ubatch-size 512
--load-mode mmap
--lazy-mode on-direct
--reasoning auto
--reasoning-effort low
--reasoning-format deepseek
--metrics
```

Q8 applies to the K/V cache, not the model weights: IQ4_XS weights and shared-Q8
MTP are unchanged. Keep `PARALLEL=1` and Prime compaction enabled. Context is a
total input/output budget, not 262,144 input tokens plus an output allowance.
After deployment run `validate-qwen-context.py --long` from `deploy/spark/prime`
on the Spark with no active tasks; it checks both effort modes, near-limit recall
and the 15% available-RAM reserve. Long prompts take longer to prefill and decode;
do not transfer short-context throughput numbers to full-context work.

Reference validation of this Qwen-only profile: a 249,943-token chat recovered
an early marker correctly, with minimum available RAM 36.12 GiB (29.69%). It
took 871 seconds overall and decoded at 12.38 token/s; short arithmetic checks
measured roughly 40–41 token/s. This is a synthetic single-slot result, not an
accuracy or capacity guarantee for arbitrary workloads. Both real OpenShell
low-effort response and high-effort Python/assertion tests returned final reports.
After switching back to short requests, retained prompt cache left 36.28 GiB
available (35.62 GiB transient minimum, 29.28%); the 15% reserve still passed.

</details>

#### OpenShell task runtime

Source files:
`deploy/spark/openshell/install.sh`,
`deploy/spark/openshell/provision-volumes.sh`,
`deploy/spark/container/openshell_runner.py`,
`deploy/spark/container/runner_launch.py`, and
`deploy/spark/systemd/prime-runner-broker.service`. Long-running HTML5 KVM
also uses `deploy/spark/container/kvm_broker.py` and
`deploy/spark/systemd/prime-kvm-broker.service`.

| Setting | Deployed value |
|---|---|
| OpenShell package | `0.1.6-1` ARM64 `.deb`, SHA256 `2f6e2b7b09399d91443fc8e25bd5db360dfee562db17bb2778ac0d0067969f85` |
| Gateway name | `spark-local` |
| Gateway | schema v2, Docker driver, loopback `127.0.0.1:17670`, mTLS, telemetry off |
| Docker attachment policy | `allow_driver_config=true`, resource admission enabled, approved Prime volumes labeled attachable for workspace `default` |
| Task service identity | `prime-runner:prime-runner` |
| Supplementary groups | `prime-web`, `prime-local-access` |
| Dashboard runtime env | `PRIME_TASK_RUNTIME=openshell` |
| Runner state root | `/var/lib/prime-runner/users` |
| Task workspace root | `/home/WEB_OWNER/prime-agent/tasks` |
| Sandbox workdir | `/project` |
| Default task limits | `memoryGiB=8`, `cpus=4`, `runtimeMinutes=30` |
| Prime daemon socket | `/tmp/prime-daemon-<task-prefix>.sock` per task |
| Prime RPC FIFO | `/tmp/prime-rpc-<task-prefix>.fifo` per task |

If a task appears stuck, expand its in-chat task trace. It reports the last
OpenShell startup/tool stage and how many seconds have passed since runtime
output. Right-click the trace or choose **Complete output…** for the
owner-scoped, live-updating redacted log; use **Download** to retain a copy.
The activity panel shows a short recent preview; **Complete output…** loads the
full log separately. The output view refreshes every three seconds. Private
reasoning and recognized credentials are hidden; events above the 262 KiB
runtime safety limit are not retained. A silent tool call may still require
waiting for the task deadline or explicitly stopping that task. **Task timeout**
in the conversation header is saved per chat. New chats inherit their project's
timeout; changing a chat's timeout does not change the project or other chats.
Set project defaults in **Project settings → Task timeout**. Existing chats
without a saved timeout and chats outside projects default to 30 minutes.
Administrators can select durations from 30 minutes through **90 days**, including
one/two/four/eight weeks. Standard users remain limited to 30 minutes and power
users to 120 minutes. The API accepts whole minutes within the caller's role limit.
The setting applies to **each new task**, not the total age of the conversation;
editing it does not extend a task already running. Tasks can finish naturally
before their deadline. Closing the browser does not stop an accepted task, but
host/API/runtime restarts or failures still interrupt it: this is a longer runtime
allowance, **not durable scheduling or automatic recovery**. Network/filesystem
permissions, model context limits and per-operation timeouts are unchanged.
KVM idle/session limits and hosted-service lifetimes are separate controls.

Five minutes before expiry, the WebUI shows a
nonmodal warning with **Extend 30 minutes** and **Keep deadline**. Each confirmed
extension adds 30 minutes to the existing deadline without restarting the task;
the warning returns five minutes before the new deadline. Without a response
(including a closed browser), the task stops on time and the chat explains why.
Saved conversation/workspace/logs remain available; a follow-up starts a new task,
not a resurrection of the expired process. Extensions are owner-only, protected
by the normal login/CSRF checks, and duplicate requests add time only once.
Role ceilings are: standard users 30 minutes (no extension), power
users 120 minutes total, administrators 129,600 minutes (90 days) total. The sandbox retains an
independent role-ceiling cutoff; the API enforces the shorter approved deadline.
Install the WebUI and protected OpenShell runner together while tasks are idle.
The install/update scripts include `timeout-controls.js`; deploy the matching
`api_v2.py`, `task_policy.py`, `openshell_runner.py` and `hosting_auth.py` together.
Task-scoped hosting capabilities now last through the role ceiling and are still
revoked immediately when the task exits; hosted-service TTLs are unchanged.
`deploy/spark/prime/validate-chat-timeout.py` exercises the real browser controls
and isolated policy API without launching a model or touching real conversations.

Each OpenShell sandbox is created with these important switches:

```text
openshell --gateway spark-local sandbox create
  --name pt-<task-prefix>
  --from local/prime-openshell-<profile>:0.9.5-<digest>
  --policy /var/lib/prime-runner/openshell-policies/<task>.yaml
  --driver-config-json <pre-provisioned Docker volume mounts>
  --cpu <task cpus>
  --memory <task memory>Gi
  --approval-mode manual|auto
  --label prime.owner=<user>
  --label prime.profile=<profile>
  --label prime.network=<restricted|internet|lan|full>
  --label prime.task=<task-id>
  --detach
  --no-auto-providers
  --no-tty
  -- /bin/sleep infinity
```

Prime is then executed inside the sandbox with:

```text
timeout --signal=TERM --kill-after=15s <runtime>m
openshell --gateway spark-local sandbox exec
  --name pt-<task-prefix>
  --workdir /project
  --no-tty
  --env HOME=/home/prime
  --env NO_PROXY=127.0.0.1,localhost,::1
  --env no_proxy=127.0.0.1,localhost,::1
  --env TINI_SUBREAPER=1
  --env PATH=/home/prime/.prime/tools/npm/bin:/project/.venv/bin:/usr/local/bin:/usr/bin:/bin
  --env XDG_CACHE_HOME=/home/prime/.prime/cache
  --env UV_CACHE_DIR=/home/prime/.prime/cache/uv
  --env PIP_CACHE_DIR=/home/prime/.prime/cache/pip
  --env NPM_CONFIG_CACHE=/home/prime/.prime/cache/npm
  --env NPM_CONFIG_PREFIX=/home/prime/.prime/tools/npm
  --env PLAYWRIGHT_BROWSERS_PATH=/home/prime/.prime/tools/playwright
  --env PRIME_AGENT_KERNEL_PYTHON=/opt/prime-kernel/bin/python
  --env IPYTHONDIR=/home/prime/.prime/ipython
  -- /usr/local/bin/prime-container-entrypoint
     --cwd /project
     --mode rpc
     --daemon-socket /tmp/prime-daemon-<task-prefix>.sock
     --provider <selected provider>
     --model <selected model>
     --thinking <selected effort>
```

When execution mode is **Deny tools**, the runner also passes `--no-tools`.
Existing conversations add either `--resume SESSION_ID` or `--fork SESSION_ID`.

The default OpenShell filesystem policy makes these paths read-only:

```text
/usr
/lib
/proc
/etc
/opt/prime-kernel
/run/prime-gateway
/home/prime/.prime/agent/project-sources
/project-files/<approved-source>
```

and only these paths writable:

```text
/home/prime/.prime
/project
/tmp
/dev/null
/dev/urandom
/dev/random
/dev/shm
```

The device entries are granted when the sandbox is created. Chromium's TLS
runtime reads the kernel random devices and uses shared memory; because
OpenShell confinement is monotonic, adding these paths to an already-running
sandbox cannot repair a browser process that started without them.

The sandbox receives Docker bind volumes only through pre-provisioned local
volumes:

| Volume | Sandbox path | Mode |
|---|---|---|
| `prime-USER-prime` | `/home/prime/.prime` | read/write |
| `prime-USER-workspace` | `/project` | read/write |
| `prime-USER-gateway-MODE` | `/run/prime-gateway` | read-only |
| `prime-shared-mnt`, `prime-shared-media`, `prime-shared-srv`, `prime-shared-opt` | `/project-files/...` | read-only, explicitly approved paths only |

The local-path picker still rejects arbitrary `/home` paths. The controlled
`~/prime-agent/tasks/USER/` workspace is the only home-backed writeable task
mount in the default Spark recipe.

New WebUI accounts are provisioned on first task launch. The runner prepares
owner-specific directories, waits for its model gateway, then asks the protected
`prime-volume-provisioner.service` to register the eight fixed per-user volumes.
This closes the installer-only provisioning gap: adding an account no longer
requires rerunning the installer. Existing conflicting mappings are rejected,
never removed or repointed; tasks receive neither Docker access nor the provisioner
socket. Shared local-input volumes remain installer-managed. See the
[multi-user runtime checks](deploy/spark/openshell/README.md#new-users-and-storage-recovery).

Project source copies grant the sandbox's own runner UID read/traverse access;
host supplementary groups alone are insufficient inside OpenShell. Recovered
pre-start chats preserve their prompt and receive native-compatible metadata.
On resume, the unprivileged runner adopts a WebUI-owned recovery transcript by
copying it, retaining an exact original backup, so Prime can migrate and update
it without privileged ownership changes. No other user's storage is exposed.
The `validate-runtime-inputs.py` canary tests project-file reads and both new and
legacy recovered-chat continuation through the real runtime with synthetic data.

### Skills and additional tools

Installed skills live at `/home/prime/.prime/agent/skills` inside a task and in
the protected per-user Prime volume on the host. For compatibility with agents
that write beneath the work directory, `/project/.prime/agent/skills` is linked
to the same registry. Existing workspace-only skills are copied into the
registry and retained in a timestamped recovery directory during migration.

The WebUI provides a governed **Skills & tools** workflow:

Already-installed, reviewed distribution skills are searchable by **every user**
in **Settings → Skills & tools**. Choose an owned project and **Add to project**;
no ZIP upload or duplicate approval is required. The same list is available in
Project settings. You can also ask for a skill by name in chat. The installer
publishes five bundled skills plus the pinned 366-entry NVIDIA catalog; the
runner copies this curated shared generation into each user's own task storage
on their next launch. Personal skills are not shared or overwritten. NVIDIA
entries remain lazy-loaded. Package availability does not grant network access,
credentials, tools outside the selected profile or permission to mutate a BMC.

1. A user opens **Settings → Skills & tools**, chooses **Request skill**, and
   uploads a ZIP containing exactly one `SKILL.md` at the archive root or inside
   one top-level directory. The request declares intended access, project
   dependencies, and any required system tools.
2. An administrator reviews the request under **Admin → Skills & tools**. The UI
   exposes the requesting account, scope, archive SHA-256, requested access,
   dependencies, and system tools before approval.
3. Approval safely validates and unpacks instruction skills into the requesting
   user's host-visible `~/prime-agent/tasks/USER/.prime/agent/skills/` registry.
   Existing same-name installs are moved to recovery storage. Approval never
   executes package managers or grants root.
4. An approved skill can be enabled for a project in **Project settings →
   Project skills**. New project chats receive that selection as shared context.
   Administrators can later disable, re-enable, deny, or recoverably remove it.

Each saved credential has an owner-only **Ignore certificate errors** checkbox,
off by default. Direct HTTP and private browser adapters honor it; native
OpenShell HTTP rejects unsupported exceptions without fallback. It skips expiry,
hostname and CA checks, not network permissions, and risks credential interception.
See [certificate policy and connection renewal](docs/user-credentials.md).

For BMC/IPMI, use **New credential → Username and password** with a private IPv4
address or exact HTTPS IPv4 origin in Site / app / host. Bare addresses use HTTPS
on port 443. Prime can request approval to
create a connection. Multiple reviewed tool connections can reference this one
credential, with independent project scope and permissions.
Changing the shared login or certificate choice invalidates every referring
connection; no passwords are duplicated per tool. Existing skill-specific entries
are preserved under **Previously saved credentials**. The separate BMC creation
form and empty BMC/IPMI requirement cards are removed; their reviewed adapters
remain available to the new discovery/approval flow.

**My connections** keeps incompatible credentials visible and explains what
integration is missing when Add connection is unavailable. Saved website logins
use **Website login**, including TikTok, rather than BMC/IPMI. Prime can propose
a website/API adapter definition specifying destinations, authentication and
operations for owner review. Agent requests
appear as **Review connection request**, with **Approve connection** and **Deny
connection** choices. Approval defaults to the requesting task only; denial creates
no grant. A proposed definition and its connection can be reviewed together;
approval saves the definition privately and grants only the chosen scope.
See [website/API connections and activation](docs/website-connections.md) and
[credential setup](docs/user-credentials.md). Public website/API execution requires
`PRIME_CONNECTION_WEBSITES_ENABLED=1` on auth, dashboard API and connection broker,
in addition to existing connection/discovery flags. It does not require BMC privileges.

**Settings → My credentials → New credential** supports username/password,
API keys, bearer tokens, SSH private keys, OAuth client credentials, client
certificates and other secrets, with a name, site/app and description. Secrets
are encrypted per user and never read back. Missing fields declared by skills are
shown automatically; users can save, replace or delete their own values without
putting them in chat. **Settings → My connections** adds an opt-in
read-only pilot for GitHub repository summaries and Redfish system status. A
connection references saved values, belongs to one user, and is granted to one
project or explicitly to all that user's chats. The trusted local broker uses
credentials without returning them to the model. Private browser/KVM adapters
and IPMI/SOL are **enabled on the reference Spark**, alongside native OpenShell
HTTP injection. HTTP defaults to native; **My connections → HTTP credential
transport** allows explicit direct trusted-broker access for targets whose saved
certificate exception is required. There is no automatic fallback. They do not add credentials
to the arbitrary-code browser. Console opening/input have separate exact-action
approvals; see [connection extensions](docs/connection-extensions.md) for the
tested boundaries, exact installation flags and device compatibility limits. OAuth
refresh and MCP serving remain later work.
**The pilot is activated on the reference Spark as of October 24, 2026.** Live
synthetic tests passed user/project isolation, OpenShell task handoff and revocation.
Real iLO 4 Redfish, browser login and KVM capture also pass. The tested BMC rejects
IPMI cipher 17; the owner's explicit saved-target cipher 3 exception passed
read-only power status and SOL open/close without input. New targets default to
17; no automatic cipher downgrade is allowed. Real GitHub authentication is unverified.
Do not restart active work to enable it elsewhere. Existing installations keep credential setup disabled until
an administrator installs the dependency and enforces administrator-only access
to the shared Advanced console. See the [credential setup and activation guide](docs/user-credentials.md)
for the declaration format, isolation limits and installation steps.
The opt-in `PRIME_CONNECTION_DISCOVERY_ENABLED=1` setting on auth/API/broker lets
new eligible tasks find likely credential metadata and display an owner approval
prompt. Approval creates a connection for that running task, or its project for
24 hours, without exposing secrets. GitHub tokens and BMC logins have reviewed
mappings; other authentication types remain storage-only until an adapter exists.
See [discovery and approval](docs/user-credentials.md#agent-discovery-and-approval).
See [read-only connections](docs/connections.md) for supported operations,
restrictions, task revocation, tests and the separate idle-window activation plan.
Installed bundled BMC requirements remain available to connection discovery for
all users, without separate credential setup cards; each user saves their own
general credential. GitHub requires a reviewed enabled skill declaration as shown
in that guide. No passwords are copied between users or automatically granted.

Requests for operating-system tools enter the `Sandbox image change required`
state. They must be added to a reviewed, rebuilt, digest-pinned OpenShell image;
the dashboard does not install them into a live task. Python/npm dependencies
remain explicit review data and are installed only through the normal
non-root project-environment workflow below.

The images include pip, uv, and npm. Use a persistent project environment for
additional Python packages:

```bash
uv venv /project/.venv
uv pip install --python /project/.venv/bin/python PACKAGE
```

Select **Internet** for tasks that must download packages. Caches and user-level
npm/Playwright content persist under `/home/prime/.prime`; `/usr` remains
read-only and tasks do not receive sudo. System binaries must be added to a
reviewed image profile. The `network-operations` profile includes Chromium and
ipmitool for browser-assisted BMC and IPMI work.

The supported Spark bundle includes Prime-native `bmc-headless-browser`,
`bmc-html5-kvm`, and `ipmi-redfish-bmc` packages. The bounded page-action
browser adapter runs Playwright and the
profile's existing Chromium in a clean, per-browser subprocess so Prime's
persistent IPython event loop cannot retain Playwright connection state. The
private pipe bridge uses worker threads instead of IPython's asyncio subprocess
child watcher, keeping consecutive launches reliable after cancellation. Each
operation has a bounded timeout and captures worker diagnostics. Both adapters require explicit confirmation before any
power-changing action. Credentials are supplied only at runtime. Prime sees the
short skill metadata for routing, but imports these adapters only after a task
selects them. Playwright is present only in the `network-operations` image and
starts only when the BMC browser is opened.

The `bmc-html5-kvm` skill uses `PrivateKVMClient` and an authorized saved
connection for control. Select the intended connection with `connections()`,
open with an explicit retained request ID, inspect a capture, then request input.
Each exact input requires **Settings → My connections → Console action approvals**;
`confirm=True` is not authority. The client never automatically retries a key or
creates a replacement action ID. See [private console setup and receipts](docs/connection-extensions.md#durable-action-receipts).
Private sessions remain task-bound, with a one-hour maximum and five-minute idle
limit; the legacy cross-task popout is not yet available for private sessions.
Unsupported login/console layouts must be reported, not bypassed with scripts.

The older `KVMClient` keeps a read-only HTML5 session in a dedicated,
owner-scoped OpenShell sandbox across Prime tasks. It requires the
`network-operations` profile with **LAN/VPN or Full network** mode. The launcher
mounts the owner's KVM control channel at `/run/prime-kvm` and sets
`PRIME_KVM_SOCKET=/run/prime-kvm/kvm.sock` for those combinations. The KVM worker
itself retains LAN egress. Two sessions are allowed per owner. List existing
sessions first and connect by session ID. Repeated creation at the same BMC
origin and TLS setting reuses that session without reloading it; Redfish API URLs
are rejected as non-console targets. Inspect
on-demand PNG/JPEG frames. Keyboard, mouse, form input and focus clicks are now
rejected by both the old client and its host broker, even for stale task images.
It cannot automate new logins; use the saved-connection path for that.
`capture('console.png')` saves below `/project`. `inspect()` lists visible controls,
login-page presence, and frame indexes without exposing form values.
`KVMClient.pages()` returns a validated list of `{index, url, title}` objects;
the raw worker/broker protocol instead returns `{"pages": [...]}`. A polling or
parsing failure never authorizes repeating console input. For saved connections,
[durable action receipts](docs/connection-extensions.md#durable-action-receipts)
prevent a human-approved KVM/SOL action from being dispatched twice and expose
uncertain outcomes in Settings. The old general KVM socket is read-only;
arbitrary browser scripts remain outside this receipt guarantee and must not
be used to evade console approvals.
Capture replies use complete, newline-framed socket writes, bounded to 3.5 MB
of JSON and 2 MB per decoded image. An incomplete reply raises a transport error
without overwriting an existing capture; do not infer the console state or send
blind BIOS input when capture fails. Socket regressions cover large frames,
slow readers, fragmentation and disconnects; `validate-kvm-broker.py` also checks
large real Chromium JPEG/PNG captures and their read-only viewer feed.
`inspect()['consoleSurfaces']` gives each visible canvas/video's `frameIndex` and
`selector`. Embedded consoles use `select_frame(surface['frameIndex'])`; do not
guess frame 0 or assume a second browser tab exists.
Normal query-string routes and initial same-host HTTP-to-HTTPS redirects are
supported. The private adapter handles focus on its verified console surface;
legacy `focus_console` is disabled along with other input methods. A login
page, mounted media, or consumed boot override is not evidence that an installer
booted. Cross-origin frames and redirects remain blocked.
Sessions expire after 45 minutes idle or eight hours total, and do not survive
a broker restart, host reboot, or BMC idle timeout. The initial target
is HPE iLO 5; a live iLO console remains to be validated. The BMC account
needs Remote Console privilege, the feature enabled, and a supporting license.
The skill does not automate virtual media or guarantee an uninterrupted install;
keep the iLO session and media lifecycle under operator review.

Use **Console viewer ↗** beside the conversation title to open a separate,
read-only window showing the agent's browser or HTML5 KVM page. Select a source,
pause/resume the view, or switch between fit-to-window and actual size. A visible
viewer requests frames about once per second; hidden/closed viewers stop requesting
new frames. Closing the viewer never closes the agent's browser or KVM session,
and viewing does not extend KVM's idle timeout. Frame age and stale/busy/closed
states distinguish live output from an old image. New console sources appear
automatically in an already-open viewer; browsers require a user click to open
the popout initially.

SOL feeds show the agent's last rendered `read()` result when the adapter is used
with a supported direct-IPMI transport; the viewer does **not** enable SOL in the
current OpenShell HTTP-only deployment. Console feeds are isolated by authenticated
owner, contain only the latest bounded image/text (not a video recording), and
never accept keyboard/mouse input. Closed feeds clear their pixels/text; abrupt
task exits show stale output, which stops being served after one hour. Runtime
snapshots live in `/project/.prime-console` (the owner's host task workspace),
not in chat logs or Git. Treat visible console contents as sensitive.

The package also contains an interactive IPMI Serial-over-LAN adapter, but
**direct IPMI/SOL is not available through the deployed OpenShell HTTP(S)
gateway**, including Full mode. It now fails fast with that explanation;
use the saved-credential **trusted host IPMI/SOL adapter** described in
[connection extensions](docs/connection-extensions.md), or Redfish/HTML5 KVM.
It defaults to cipher 17 (a saved password entry's Connection compatibility
settings or an older reusable target may explicitly select encrypted cipher3)
and requires explicit approval to open SOL and for each input.
In a separately authorized environment with
direct IPMI transport, the adapter uses `lanplus`, a private pseudo-terminal,
and a bounded ANSI/VT100 screen renderer for BIOS and boot text. Inspect
`sol_info()` first; then use `with bmc.sol_session() as sol:` to read the screen.
Sending a key or text requires authorization for the exact target and action
and `confirm=True`. HPE firmware must have its Virtual Serial Port and BIOS
serial-console redirection configured, and the booting installer or OS must
output to serial. SOL does not display graphical KVM. The browser skill
does not provide a persistent HTML5 KVM controller; use the separate KVM
skill for a longer session, subject to the bounds above.
See the bundled skills' `SKILL.md` files for the bounded API and safety rules.

Task model and HTTP proxy connections use the bounded loopback relay packaged
at `/usr/local/lib/prime-gateway-relay.py`, on ports 31000 and 31080 respectively.
A rejected or cancelled connection does not terminate its listener. Egress
still passes through the selected owner gateway Unix socket; this does not
enable direct networking. Network-operations tasks also receive short runtime
instructions on correct IPython/browser use, session reuse, and transport limits.
The managed KVM instructions are at
`/home/prime/.prime/agent/skills/bmc-html5-kvm/SKILL.md` inside tasks. Run
`deploy/spark/prime/validate-prime-kvm-task.py` as the WebUI owner for a full
local-model/runner/IPython/KVM fixture test; it makes a synthetic test conversation
and fails on unexpected tool errors, absent final reports, or missing fixture
evidence. It uses the production routing decision and does not contact a real BMC.

Qwen is the local default in **all six profiles**; approved external models may
also implement code. Nemotron remains disabled and cannot implement nontrivial
code. Auto starts low and the agent chooses bounded child effort, such as
`rlm.spawn(..., model="spark-qwen/qwen3.8-flash-next", thinking="medium")`.
Manual effort settings persist; choose Auto to adopt agent selection. Delegation
is prompt-guided, not a Python execution lock or a self-modifying parent effort.
The protected gateway lists exact approved external IDs at `/routing-models`
and rejects cloud requests without a current account/model approval. Installation
does not create that approval. The existing external adapter is Codex OAuth;
other providers need separate gateway support. No model choice expands tool
permissions or authorizes BMC actions, posting or live trades.
See [model routing rules](docs/model-routing.md) for precedence, adaptive effort,
external approval requirements, and administrator configuration.

`deploy/spark/prime/install-skills.sh` also validates and stores all 366 upstream
NVIDIA skills unchanged in protected global Prime state. Prime advertises one
`prime-nvidia-catalog` router and loads only a selected skill on demand;
directly advertising every entry would consume roughly 13,000 tokens before
each task. Catalog instructions do not override OpenShell access, role,
confirmation, or immutable-image boundaries. Re-running the installer is
recoverable. To use an already-reviewed checkout without another clone:

```bash
deploy/spark/prime/install-skills.sh --nvidia-source /path/to/NVIDIA-skills
```

The installer publishes a metadata-only, owner-scoped skill inventory for the
WebUI. In a project, open **Project settings → Project skills** and search the
installed Prime and NVIDIA entries. Selecting a catalog skill gives Prime its
on-demand path without loading the entire catalog into every prompt. New skill
archives still require administrator review. An older install can refresh just
the inventory with `install-managed-skills.py --inventory-only` for its owner.

OpenShell updates require zero existing sandboxes, including idle ones. The
WebUI reports this blocker. Review and finish a sandbox's work before removing
it; an update never deletes sandboxes automatically. A newer upstream release
must also match Prime's reviewed installer pin before the update is applied,
so a later WebUI reinstall cannot silently downgrade the package. OpenShell
0.0.x to 0.1.x is a breaking migration, not a one-click update; the backup,
gateway schema conversion, client re-registration, and Docker volume-label
procedure is in the [OpenShell operations guide](deploy/spark/openshell/README.md).

## Firewall examples

Expose only the chosen HTTPS port to private LAN/VPN sources. Never expose the
backend ports 8764, 8765, 7681, 30000, or 30001.

Ubuntu with UFW:

```bash
sudo ufw allow from 192.168.0.0/16 to any port 8443 proto tcp
```

RHEL/SLES with firewalld (adjust the source range):

```bash
sudo firewall-cmd --permanent --new-zone=prime-private
sudo firewall-cmd --permanent --zone=prime-private --add-source=192.168.0.0/16
sudo firewall-cmd --permanent --zone=prime-private --add-port=8443/tcp
sudo firewall-cmd --reload
```

The supplied Nginx configuration independently allows loopback, RFC1918, and
`100.64.0.0/10` sources and denies public source addresses.

## First use

1. Sign in with the WebUI username created during installation (initially the
   installer account's name) and the dedicated password set by
   `prime-web-password`. This is not PAM or Linux-password authentication.
2. Open **Settings → Add provider** to configure an API-key or custom
   OpenAI-compatible provider. Secrets are accepted write-only and are never
   returned to the browser.
3. Alternatively run `prime-agent`, enter `/login`, and configure a supported
   subscription provider such as ChatGPT/Codex.
4. Choose a model and effort level. Under **Security prompts**, keep **Ask each
   task** or choose **Always allow for this chat**. Project settings offer the
   equivalent project default; a new standalone chat asks once before saving it.
5. Administrators can add users and assign `user`, `power_user`, or `admin` from
   the Admin panel.

For a DGX Spark on this branch, select Qwen and Auto effort. Qwen's endpoint
must remain loopback-only; retained Nemotron remains disabled.

## Operations

```bash
systemctl --user status prime-auth prime-dashboard-api
systemctl --user restart prime-auth prime-dashboard-api
journalctl --user -u prime-dashboard-api -f
systemctl status prime-model-gateway prime-runner-broker prime-kvm-broker prime-hosting-broker
prime-web-password
```

Nginx and certificate checks:

```bash
sudo nginx -t
sudo systemctl status nginx
curl -kI https://127.0.0.1:8443/login.html
```

Configuration and data live under:

- `~/prime-dgx-dashboard/` — installed WebUI application
- `~/prime-dgx-agent/` — legacy host-mode workspace and uploads
- `~/prime-agent/tasks/USER/` — host-visible OpenShell task workspace mounted
  as `/project`
- `~/.prime/agent/` — Prime sessions/settings and WebUI metadata
- `~/.config/prime-agent/web-auth.json` — mode-0600 password records
- `~/.config/prime-agent/web-sessions.json` — mode-0600 durable WebUI sessions
- `/var/lib/prime-runner/users/USER/` — isolated Prime state
- `/var/lib/prime-runner/credentials/` — protected global/per-user gateway credentials
- `/var/lib/prime-runner/openshell-image-digests.json` — approved immutable profile images
- `/var/www/prime-agent/` — static browser assets
- `/etc/nginx/prime-agent-{ca,tls}/` — private CA and server certificate

Back up the configuration/state directories above, including the host task
workspace and protected runner state, plus Nginx TLS/configuration before an
upgrade. Never commit credentials, provider settings, sessions, or TLS keys.

## Updating

Software updates are in **Admin → Software updates**, available only to administrators.
Use **Check compatibility with local model** beside any component to request a saved,
advisory local-Qwen review before deciding on an upgrade. The review waits for idle
work, briefly reserves local inference, and never installs software or changes
OpenShell’s reviewed-version gate. See the [OpenShell 0.1.10 assessment and review
workflow](docs/updates/openshell-0.1.10-review.md) for tested checks, remaining risks,
privacy boundaries and qualification requirements. The approved OpenShell pin
remains **0.1.6**.

**Track `main` for the current configuration.** The Admin WebUI updater follows
published GitHub **release tags**; it does not fetch new commits from `main`.
Use the manual Git workflow below for unreleased changes. The UI version remains
the base `0.5.47`; use the branch and Git commit to identify this build. No release
tag was changed by promoting the Qwen configuration to `main`.

Administrators can check and install published releases from **Admin → Software updates**. Prime
Agent updates use the official versioned artifact and verify its published
SHA256SUMS entry. **The Prime Agent button updates host tools only**, not the
OpenShell task images. Upstream 0.10.x npm packages can migrate the host launcher
to Rust; first-run progress is not a failed installation. The updater verifies
both package identity/version and the successfully executed CLI version, tolerates
migration progress, and reports the failed phase instead of a blank error.
An already-current package is verified without reinstalling it.

OpenShell tasks remain pinned to the separately reviewed Prime 0.9.5 image and
checksum. A WebUI update rebuilds/verifies the six profiles using its reviewed
pin, not the host's newest version. Upgrading those tasks to a new Prime runtime
requires separate API/skill compatibility testing. The managed task-workspace `AGENTS.md` explicitly
uses Prime 0.9.5's `rlm.spawn` API with the exact
`spark-qwen/qwen3.8-flash-next` selector and runs `agent_message.send` only
inside `ipython`. An older managed policy is backed up before replacement;
unrelated custom policies are left untouched. The immutable kernel installs and
import-verifies every Python-backed skill bundled with the pinned Prime release,
including agent messaging and observation. The WebUI updater resolves an
immutable GitHub release tag.
OpenShell appears in the same section and updates only from NVIDIA's latest
stable ARM64 release **matching Prime's reviewed installer pin**. A newer upstream
release is not automatically approved: Admin shows **Requires Prime compatibility
update** with the reason and disables installation until a matching reviewed Prime
update is installed. The API independently checks the pin before starting the updater.
The updater verifies both NVIDIA's published checksum and Prime's pinned package
checksum, runs the candidate gateway's configuration preflight before installing,
and checks for sandboxes again after downloading. OpenShell sandboxes—including
hosting/KVM sandboxes—must be absent; they are never deleted automatically.
After restart, bounded readiness checks verify both WebUI and task-runner
connections; an already-installed retry also verifies them before reporting success.
Failure messages name the failed phase. Existing 0.0.x installations still require
the documented migration rather than a one-click upgrade.
In-app release checks require an authenticated
[GitHub CLI](https://cli.github.com/) installation because this repository is
public, but the current updater uses authenticated GitHub CLI requests to avoid
anonymous API limits; core chat operation does not require `gh`.

Selecting **Admin** replaces the chat pane with a wider administration
workspace. **OpenShell sandboxes** checks every workspace and displays the
associated Prime task, saved status, and whether a WebUI task is actually
active. An administrator may stop and delete a reviewed, inactive Prime task
sandbox only after typing its exact name. The server checks again for active
tasks and non-idle sandbox processes; it never cleans sandboxes automatically.
Task logs, conversations, and the host task workspace are retained. Deleting
a sandbox can still discard sandbox-local state, so inspect it first.

If an existing clone was created with `--single-branch only-qwen38flash`, first
add `main` to its fetch configuration (this does not discard local work):

```bash
git remote set-branches --add origin main
```

For a manual upgrade of a clean, branch-tracking checkout (back up configuration
and data first; preserve any local edits instead of resetting them):

```bash
git fetch origin main
git switch main
git merge --ff-only origin/main
./install.sh --skip-packages --skip-prime --skip-password \
  --bind-address 192.168.1.50 --server-name prime.example.lan
```

For an existing OpenShell deployment, also apply the runtime update (with no
active Prime tasks, KVM consoles or managed hosting services), then refresh managed skills:

```bash
deploy/spark/openshell/install.sh
deploy/spark/prime/install-skills.sh --bundled-only
```

This rebuilds/verifies all six immutable images, refreshes the privileged
helpers and managed workspace policy, and activates the OpenShell task runtime.
Do not treat a static WebUI copy alone as a completed runtime upgrade. The
in-app WebUI updater performs this OpenShell step automatically. Existing custom
workspace policies are preserved; per-task model routing guidance still applies.

Validate the installed runtime as the WebUI owner:

```bash
bash scripts/validate-release.sh
python3 deploy/spark/prime/validate-prime-kvm-task.py
```

The model-driven check needs the local Qwen service and the installed owner KVM
broker. It runs only against a synthetic local BMC, retains a diagnostic test
conversation, and closes its fixture session. Set `PRIME_KVM_TEST_HOST` to the
Spark's private IP if it is not the recipe default. It does not verify a real
BMC login, console license, or server boot.

## Security and limitations

### Managed LAN web hosting

Prime's installed `lan-web-host` skill publishes selected ISO/files or a web app
from a dedicated OpenShell container and returns the **Spark's LAN IP and port**,
not a container address. Use LAN/Full network access with tools enabled. Related
tasks can discover project-scoped services; hosting survives task completion,
defaults to 24 hours, and supports renew/stop controls. Static hosting supports
HTTP byte ranges for BMC virtual media. Only deliberately staged content under
`/project/hosted/` is published. URLs are unauthenticated HTTP on the LAN, not
automatic Internet exposure. Four services maximum, 2 CPUs/1 GiB each, host ports
18080–18111. No model services need to be restarted.

See the [LAN hosting guide](docs/lan-web-hosting.md) for exact container parameters,
Python/Node app configuration, shared-service discovery, address selection,
firewall requirements, administrator controls and reproducible network tests.

### Runtime boundaries

Read the [security hardening guide](deploy/spark/security/README.md),
[OpenShell runtime-image guide](deploy/spark/container/README.md), and
[OpenShell operations guide](deploy/spark/openshell/README.md). In v0.5.14,
Prime tasks execute inside OpenShell sandboxes launched by the dedicated
`prime-runner` service identity, with protected per-user Prime state and a
host-visible task workspace under `~/prime-agent/tasks/USER/`. That workspace is
mounted as `/project` inside the sandbox; credentials, sessions, the Docker
socket, and arbitrary home-directory paths are not mounted. Each task also uses
its own sandbox-local Prime control socket so stale OpenShell worker records
cannot poison later resumes. The API retains no-new-privileges, the gateway is
loopback-only with mTLS, and full-network mode remains intentionally powerful
and limited to confirmed power-user/administrator tasks.

The **Always allow** setting is owner-scoped and stored with the chat or project,
not as a global bypass. The API honors it only when the sandbox image, execution
mode, network mode, policy-proposal mode, and local paths exactly match the saved
policy. Changing any of those controls requires the new policy to be saved in
that scope. Role restrictions, OpenShell isolation, resource limits, and the
read-only treatment of approved host paths remain enforced.

WebUI logins remain valid for up to 30 days without activity and 180 days total,
and survive `prime-auth.service` or WebUI updates through the private
mode-0600 session store. Explicit sign-out, password rotation, administrator
revocation, account disablement/deletion, idle expiry, and absolute expiry all
invalidate access. A v0.5.14 upgrade restarts the authentication service once,
so the first deployment may require one final sign-in before durable sessions
take effect.

This project provides research and workflow tooling, not investment advice or an
unattended live-trading system. Keep broker credentials and deterministic risk
controls outside model processes.

## Development and verification

```bash
python3 -m unittest discover -s deploy/spark/dashboard -p 'test*.py' -v
node --check deploy/spark/dashboard/app-v2.js
bash -n install.sh deploy/spark/update/update-prime-agent.sh \
  deploy/spark/update/update-webui.sh deploy/spark/update/update-openshell.sh
```

Run `./scripts/validate-release.sh` before publishing a change. Keep operational
history, private system notes, CAD projects, and specialized agent skills outside
the deployable WebUI repository.

## License

No license has been selected yet. Until one is added, the repository remains
all-rights-reserved by its owner.
