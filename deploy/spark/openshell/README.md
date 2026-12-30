# OpenShell runtime

The DGX Spark release runs WebUI tasks inside NVIDIA OpenShell sandboxes through
the local Docker driver. OpenShell replaces the earlier task-container runtime
for production use.

The reviewed package is NVIDIA OpenShell `0.1.6-1` for ARM64, with SHA256
`2f6e2b7b09399d91443fc8e25bd5db360dfee562db17bb2778ac0d0067969f85`.
The single source is `release.json`, deployed as
`~/prime-update/openshell-release.json` for both the API and updater. A stale
source checkout cannot silently change the installed approval. Missing/invalid
approval fails closed; publish it only with the matching reviewed runtime code.

For 0.1.5 → 0.1.6, retain mTLS and validate with the real local TLS directory.
Never enable `allow_unauthenticated_users` as an upgrade workaround. Docker's
supervisor and injected sandbox runtime must both be 0.1.6; the updater prepares
both images before stopping the gateway. Prime 0.9.5 workload images stay pinned.
See [upstream 0.1.6 upgrade notes](https://github.com/NVIDIA/OpenShell/releases/tag/v0.1.6).

The root-provisioned `/var/lib/prime-runner/openshell-maintenance.lock` inode is
shared by task launchers, API admission, native/private credential workers,
hosting and KVM startup. Never replace/delete it while services are running.
The updater holds an exclusive lease through inventory, installation and
verification; competing work gets an explicit retry message. Existing sandboxes
block the update and are never automatically deleted. Only a competing updater's
own lock failure leaves the current operation's status unchanged.

Before package installation the updater downloads the previous package, stops the
idle gateway and archives its configuration/state into a private
`~/.prime/agent/openshell-backup.*` directory. Keep this archive private: it contains
authentication state. Recovery is an operator action: block new admissions,
preserve any newer state, stop the gateway, reinstall the saved package (with
explicit downgrade approval), and restore the matching saved state if required.
Do not restore older state over newly created user work. Retain old runtime images.

Existing Prime deployments from before these guards need the one-time migration
before the broad installer or an OpenShell update. From a reviewed checkout run
`bash deploy/spark/openshell/install-update-guards.sh --activate-while-idle` as the
WebUI host owner. It checks every user's tasks and all workspaces, makes a private
code backup, briefly pauses Nginx to prevent new external submissions, rechecks
idle state and installs/restarts only the necessary guards. It never stops a
running task or deletes a sandbox. Nginx is restored on failure. The WebUI updater
performs this migration automatically when the guard is missing. Keep the old
checkout unchanged if it contains local edits; use a separate reviewed checkout.
Fresh deployments create the guard during normal installation.

An update/no-op retry succeeds only after actual fresh sandbox execution with
IPython, streamed output, interrupted exec and cleanup—not gateway status alone.
After a version migration, also run the synthetic native-connection,
private-browser/console, ordinary-user/shared-skill and LAN-hosting validators
while idle. These extended checks are operator acceptance, not claims implied by
the updater's smaller built-in canary. Do not exercise real BMC input/power controls.

For 0.1.4 → 0.1.5, preserve gateway state/configuration and old audit logs in a
protected backup before upgrading while idle. Supervisor OCSF filenames changed
from `openshell-ocsf.*.log` to `openshell-ocsf.*.jsonl`; external collectors need
matching updates. Prime does not currently glob those files. CLI metadata labels
remain compatible; this deployment uses Docker, not Kubernetes, a custom compute
driver or the Go SDK. Keep the existing pinned Prime task images and network
policy; rerun real task and saved-connection canaries after package installation.
See [upstream 0.1.5 upgrade notes](https://github.com/NVIDIA/OpenShell/releases/tag/v0.1.5).
The loopback `spark-local` gateway uses schema v2, Docker, mTLS, a 256-process
per-sandbox cap, and disabled telemetry. It enables caller driver config only
with resource admission enabled; Prime's pre-provisioned bind-backed Docker
volumes carry `openshell.ai/sandbox-attachable=true` and
`openshell.ai/sandbox-attachable-workspace=default`. The host paths themselves
are not removed when an unlabeled Docker volume definition is recreated.

Settings distinguishes an upstream release from a Prime-approved upgrade. If the
latest release differs from the installed approval manifest, the button shows **Requires Prime
compatibility update** and explains the blocker. Both API and updater enforce it.
The updater checks published and pinned SHA256 values, validates the current
configuration with the candidate gateway, and rechecks sandbox absence just before
installation. Finish existing tasks/hosting/KVM work first; no sandbox is removed
automatically. Do not bypass the reviewed pin merely to enable a newer release.
Gateway restart is followed by bounded readiness checks for both client identities,
not a single immediate connection attempt. Retrying an already-installed version
also checks readiness before reporting success.

## Prerequisites

Run on Ubuntu 24.04 ARM64 DGX Spark as the non-root WebUI/Docker owner.

- Docker 28 or newer with GPU support.
- `jq`, `acl`, `rsync`, `curl`, `sudo`, and user systemd services.
- Healthy Qwen service on `127.0.0.1:30001`; Nemotron may remain disabled.
- No active OpenShell sandboxes during install or update.
- Stop managed hosting services explicitly before upgrading; the installer
  refuses to interrupt existing ISO/app hosting.

## Adaptive effort and protected external inference

WebUI Auto starts the parent at low effort. Prime may select medium or high for
bounded child tasks and use an exact external model listed by the protected
gateway at `http://127.0.0.1:31000/routing-models` inside the sandbox. Local Qwen
Medium selects native high and High selects extra-high. Routine coding stays low.
Explicit chat/project effort remains authoritative for local children.

The installer adds the policy module and the root-only
`/usr/local/libexec/prime-approve-inference-route` administration helper. It does
**not** approve cloud use. The only implemented external inference adapter is
ChatGPT/Codex OAuth (`openai-codex`); each owner, account, exact model and expiry
needs an administrator's independently verified no-training approval. Existing
credentials alone do not qualify. Unapproved requests fail closed. This controls
the model gateway, not general network traffic or native-host execution.
See [model routing](../../../docs/model-routing.md) for approval, revocation,
retention limitations, and activation without interrupting active tasks.

## New users and storage recovery

The reviewed shared-skill publisher stores versioned packages at
`/usr/local/share/prime-agent/shared-skills` (root-owned). The runner's
`shared_skills.py` copies the current generation into each user's own Prime agent
volume at next launch and registers the five bundled skills plus the lazy NVIDIA
catalog. Existing personal names are preserved; explicit project selections use
the generation-qualified path. Never share an administrator's mutable skill tree.

Run `deploy/spark/prime/install-skills.sh` with its pinned clean NVIDIA checkout
to publish all 371 entries on first setup. Later `--inventory-only` updates
refresh bundled packages and preserve an already-published NVIDIA catalog; they
do not promote a private user's old catalog into global state. A first multi-user
upgrade from an older install should run the pinned skill installer or the
operator-only `install-managed-skills.py --publish-shared-only --owner USER
--bundled PATH --nvidia-source CLEAN_PINNED_CHECKOUT` while idle.
The protected metadata index makes installed skills discoverable to all WebUI
accounts, without exposing anyone's personal uploaded skill inventory.
`validate-shared-skill-runtime.py` tests a fresh ordinary-user task and selected
package reads with isolated synthetic metadata and no BMC/network access.

The installer registers existing users' volumes; first task launch now handles
new accounts too. `runner_launch.py` prepares the protected owner directories,
initializes missing managed instructions and cache/tool folders, waits for the
model gateway, and calls `prime-volume-provisioner.service` before sandbox creation.
The eight definitions are Prime state, workspace, four network gateways, KVM and
hosting access. Registration alone does not grant network, hosting or KVM authority.

The small root-managed provisioner accepts only the prime-runner Unix peer UID
and a validated owner identifier on a host-only abstract Unix socket. It accepts
no path or Docker command from its caller. Sources must be runner-owned private
directories without symlinks. Existing driver/options/admission labels must match
exactly; conflicting volumes fail closed without removal. Tasks have no Docker
socket/group access and cannot reach the provisioning socket in their namespace.

Startup ACL recovery changes only runner-owned regular files and directories,
in bounded batches. WebUI-owned recovered transcripts retain their inherited ACLs;
the runner cannot change their permissions and must not fail startup trying.
Symlinks are not traversed. Recovery does not delete conversations or prompts.

Project-source synchronization adds a named read/traverse ACL for the runner UID
to each WebUI-created project directory and a read ACL to each source file,
including previously copied files. OpenShell does not inherit the host runner's
supplementary groups. Do not fix this by opening all users' storage or mounting
the host upload tree. ACL changes use an opened, non-symlink inode and fail closed.

Recovered pre-start conversations include the native working directory and zero
usage metadata for the synthetic error message. Legacy recovery records are
normalized at resume, preserving user text and retaining an exact original in
`trash/recovery-format-backups/`. The rootless runner then adopts only matching
`recovered-<task-id>` WebUI-owned transcripts by bounded copy under a lock, with
another exact backup in `trash/recovery-ownership-backups/`. This lets Prime's
native format migration preserve ownership without failing `chown`. Ordinary
native sessions are untouched. Deleted chats stay in trash, not auto-restored.

Both installer and updater install the provisioner module/unit and the runner's
dependency. For an existing installation, activate matching files while tasks
are idle, preserve a rollback backup, and restart the broker. Check:

```bash
sudo systemctl status prime-volume-provisioner prime-model-gateway prime-runner-broker
python3 deploy/spark/prime/validate-user-runtime.py --owner TEST_USER
python3 deploy/spark/prime/validate-user-runtime.py --owner TEST_USER --tool
```

Run the canary on the Spark as the trusted WebUI host account. It exercises the
real local dashboard task API, OpenShell, Qwen and optionally IPython, using only
synthetic prompts. It does not validate browser login and does not use existing
conversations/files or external providers. Successful test chats move to recoverable
trash; failures remain available. `--role admin --effort medium` can test an actual
administrator account's explicit effort. Never use a higher role than the account.

For attachment and recovered-resume coverage, run while production is idle:

```bash
input_check_dir=$(mktemp -d)
python3 deploy/spark/prime/validate-runtime-inputs.py \
  --api-dir "$HOME/prime-dgx-dashboard" --work-dir "$input_check_dir"
```

This creates an ephemeral loopback API with isolated metadata and a dedicated
`check-runtime-inputs` storage owner, then uses the installed broker/OpenShell/Qwen
to read a synthetic project file and recall the original prompt in both new and
legacy recovered chats. It checks native v3 migration and real IPython execution.
It does not use existing user files or test browser login. Successful fixtures
move to recoverable trash; failed fixtures and evidence remain for inspection.
Deploy matching `api_v2.py` and `runner_launch.py` (installed as
`/usr/local/libexec/prime-runner-launch`); restart the dashboard API while idle.
No model/image change or credential-feature activation is needed for this repair.

## Managed LAN hosting

The full installer also installs `prime-hosting-broker.service`, an owner-scoped
control volume, launcher-issued task/project capabilities and the `lan-web-host`
skill. Dedicated `ph-` containers use the pinned development image with 2 CPUs,
1 GiB RAM, a read-only selected `/project/hosted/` subdirectory at `/site`, and
no outbound network policy or credentials. Loopback port 8000 is forwarded via
OpenShell to the Spark's assigned LAN IPv4 and a port in 18080–18111. The broker
persists lifecycle state independently of tasks, defaults to a 24-hour lifetime,
and restores unexpired services on restart. See the [complete hosting guide](../../../docs/lan-web-hosting.md)
for public-content boundaries, application environment, administration and tests.

## Install

```bash
deploy/spark/openshell/install.sh
deploy/spark/prime/install-skills.sh
systemctl --user restart prime-dashboard-api.service
deploy/spark/prime/validate.sh
```

The installer:

1. Verifies the pinned OpenShell ARM64 package and checksum.
2. Creates the dedicated `prime-runner` identity and protected state tree.
3. Installs the model gateway and runner broker.
4. Copies existing owner sessions, skills, and artifacts into
   `/var/lib/prime-runner/users/OWNER/`, while copying existing workspace files
   into `~/prime-agent/tasks/OWNER/`.
5. Installs a dashboard API drop-in that selects `PRIME_TASK_RUNTIME=openshell`.
6. Configures the loopback `spark-local` OpenShell gateway and disables
   telemetry.
7. Builds and verifies the six approved Docker task images.
8. Creates the Docker volumes that expose per-user Prime state, the
   host-visible task workspace, model gateway sockets, and approved shared
   source roots.
9. Prepares persistent skill, package-cache, npm-tool, and Playwright-browser
   directories inside each user's protected Prime-state volume.
10. Installs the reviewed `bmc-headless-browser`, `bmc-html5-kvm`, and
    `ipmi-redfish-bmc` Prime
    packages. The network-operations image includes `ipmitool` and `pyte` for
    the SOL adapter, but direct IPMI/SOL UDP is not transported by the deployed
    HTTP(S) gateway, even in Full mode; the client now fails fast rather than
    reporting a misleading profile denial. Use Redfish or KVM. The browser package
    remains for bounded BMC web-page work. The separate KVM skill uses an
    owner-scoped broker and dedicated OpenShell sandbox so its browser can
    persist across Prime tasks, up to eight hours or 45 idle minutes. It does
    not mount virtual media or survive broker/host restarts. The follow-on
    skill command pins and installs the complete NVIDIA catalog plus its lazy
    Prime router.

The image packages `gateway_relay.py` at `/usr/local/lib/prime-gateway-relay.py`.
The entrypoint starts `model` (127.0.0.1:31000 → model.sock) and, when available,
`network` (127.0.0.1:31080 → network.sock). The KVM worker uses the same network
relay. Each listener has a 64-connection bound, 30-second socket I/O timeout,
30-minute idle limit, and retries rejected/cancelled accepts without relaxing
policy. Validate task startup, Redfish, browser/IPython, and denied egress with
`deploy/spark/prime/validate-task-gateway.py` as `prime-runner`, setting
`HOME=/var/lib/prime-runner` and `PRIME_WEB_OWNER` to the configured owner.
It uses a local fixture, not a BMC; set `PRIME_KVM_TEST_HOST` for another Spark IP.
For the complete model-driven path, run `deploy/spark/prime/validate-prime-kvm-task.py`
as the WebUI owner. It uses the production routing policy (Qwen for this task)
through the actual task broker and IPython,
requires fixture-side evidence of a login and exactly one console key, and rejects
unexpected tool errors or a missing final report. `--nemotron` and `--qwen`
force a comparison without changing application routing. This creates a synthetic Prime
conversation; it never targets a real BMC. Unit/browser-only tests do not replace
this model-driven test.

Task timers now have a renewable API deadline and an independent sandbox hard
ceiling. Install `openshell_runner.py` with the matching API/UI: leaving an old
runner in place would still stop a task at the original 30-minute cutoff after
the WebUI accepted an extension. New launches have role ceilings of 30/120/129600
minutes for user/power-user/admin (administrators: 90 days). The conversation-header
**Task timeout** is persisted per chat, inherited from project settings for new
chats, and defaults to 30 minutes when not saved. It applies to each new task;
changing it does not extend a running task. The authenticated owner can add 30 minutes
before expiry, within the ceiling, from the five-minute warning. No response
means stop at the approved deadline. Broker disconnection still cleans up the
sandbox. No filesystem or network permission is changed by extending time.
Long durations do not provide restart recovery or keep a naturally completed task
alive. CLI `sandbox exec` has no additional timeout by default; the protected
runner supplies the role-ceiling cutoff and the API enforces the selected deadline.
Install matching API, policy, runner, hosting authorization helper and static UI
assets together. Hosting capabilities remain task-scoped/revoked at task exit but
cover the longer runner lifetime. KVM and hosted-service lifetimes are unchanged.

The Console viewer popout uses bounded owner-workspace snapshots from the
`console_feed.py` helper installed in every task image, the dashboard, and the
KVM broker. Browser/KVM capture is demand-driven at roughly one second; the KVM
observer does not update agent idle activity. SOL publishes only when its agent
reads the terminal, and remains unavailable over the deployed HTTP-only gateway.
No control socket is exposed to the browser/API. The static installer deploys
`console-viewer.html` plus its JS/CSS; all upgrades must copy `console_feed.py`
alongside `api_v2.py`. The KVM broker receives the configured
`PRIME_RUNNER_WORKSPACE_ROOT` so custom workspace locations stay consistent.
Run `validate-console-viewer.py` in the network-operations image against the
dashboard source for the offline live-frame, rendering, and authentication test;
the KVM broker validator also checks that viewer frames arrive and clear on close.
It exercises large real Chromium JPEG/PNG captures. Broker/client socket replies
must be complete and newline-framed, with the existing 3.5 MB JSON / 2 MB decoded
image limits retained. Incomplete replies fail explicitly without replacing an
existing screenshot. `test_kvm_transport.py` covers slow readers, fragmentation,
disconnects and bounds. Deploy the matching broker, managed skill and rebuilt
image manifest together; restart the broker only after checking for active KVM
sessions, since its sessions do not survive a restart.

The installed `AGENTS.managed.md` and per-task runtime context assign all
nontrivial code generation to Qwen across all profiles. The WebUI additionally
routes recognized coding requests and Development/Network operations tasks
directly to Qwen, retaining coding routes on follow-ups. Qwen must be enabled;
there is no silent Nemotron implementation fallback. Existing managed workspace
policies are backed up and refreshed by installation/provisioning; custom
workspace policies are not overwritten. The Qwen-only recipe disables Nemotron
without deleting its artifacts. Auto effort selects low for routine requests
and high for code/complex operations, while preserving manual chat overrides.
The host catalog and protected runner both enable reasoning-effort forwarding
and advertise 262,144 context. Refresh the protected launcher when updating;
changing only the WebUI does not update isolated model metadata.
Unexpected code subtasks in a low-effort conversation rely on the agent following
the explicit high-effort Qwen delegation policy (`thinking="high"`),
not on an executable-code enforcement hook.

Inside a task sandbox, `/project` maps to `~/prime-agent/tasks/OWNER/` on the
host. Prime state remains protected under `/var/lib/prime-runner/users/OWNER/`.
The local-path picker still rejects arbitrary `/home` paths; the home-backed
task workspace is the controlled exception created by the installer.

Task images provide pip, uv, and npm, but tasks remain non-root and `/usr`
remains read-only. Install Python dependencies into `/project/.venv`; npm user
tools, package caches, downloaded browser engines, and registered skills persist
under `/home/prime/.prime`. Package downloads require the task's **Internet**
network mode. The `network-operations` profile includes reviewed Chromium and
ipmitool binaries for BMC work without runtime system-package installation.

`deploy/spark/prime/install-skills.sh` clones the official NVIDIA skills
repository at commit `fd9f1466ff8a39178e488981e8b5118709392949`, validates all
366 skills and their size/path bounds, and installs the unchanged upstream tree
under `/home/prime/.prime/agent/catalogs/nvidia`. Only the small
`prime-nvidia-catalog` router is advertised in every Prime prompt; it searches
and reads a selected upstream skill on demand. This keeps the catalog globally
available without adding roughly 13,000 description tokens to every task.
Re-running the command moves prior managed packages and catalog content to
timestamped recovery storage. Use
`--nvidia-source /path/to/reviewed/checkout` for an offline checkout at the same
pinned commit.

The BMC browser uses `/usr/bin/chromium` from the immutable profile and does not
run `apt` or download a Playwright browser. Both BMC packages require runtime
credentials, never store them, and require an explicit `confirm=True` gate for
power-changing actions. Their presence does not grant LAN access: select the
role-authorized `network-operations` profile and LAN/VPN or Full policy for an actual BMC
task. For those combinations the runner mounts the owner's LAN gateway read-only
at `/run/prime-kvm` and sets `PRIME_KVM_SOCKET=/run/prime-kvm/kvm.sock` so the
KVM control channel remains available with Full egress. Its separate browser
worker still uses LAN egress. Restricted/Internet tasks receive no such mount.
The small Python adapters are preinstalled in Prime's immutable kernel so
Prime can invoke them reliably, but they are imported only when selected.
Playwright is installed only in `network-operations` and starts only when the
headless browser context is opened. The adapter isolates Playwright and
Chromium in a clean worker subprocess, communicates over a thread-backed private
standard-I/O bridge that remains reliable across repeated launches in Prime's
persistent IPython loop, bounds every operation, and captures worker errors. Chromium receives a
private ephemeral HOME/XDG directory under `/tmp` and runs without GPU or
zygote subprocesses so it remains compatible with OpenShell's read-only home
and process isolation.

The WebUI's **Security prompts** control can persist **Always allow** at a chat
or project scope. The dashboard API accepts quiet execution/network/file
confirmation only when the full task policy exactly matches an owner-scoped
saved policy. This does not broaden role permissions or weaken the sandbox;
changing access settings changes the policy and invalidates the previous match.

## Verify

```bash
openshell --gateway spark-local status
sudo -u prime-runner env HOME=/var/lib/prime-runner openshell --gateway spark-local status
systemctl status prime-model-gateway prime-runner-broker prime-kvm-broker
systemctl --user status openshell-gateway prime-dashboard-api
deploy/spark/prime/validate.sh
```

The gateway must listen only on loopback with mTLS. The installer copies the
reviewed image context to a temporary directory, normalizes its timestamps and
file modes, and requires every locally built image ID to match
`deploy/spark/openshell/image-digests.json`. A mismatch remains a review gate,
not an automatic upgrade.

## Updates

Administrators can update OpenShell from Settings. The updater checks the latest
stable `NVIDIA/OpenShell` release, accepts only the ARM64 `.deb`, verifies the
published checksum file, refuses to run while sandboxes exist, restarts the
gateway, validates owner and `prime-runner` access, records the installed
version, and restarts the dashboard API.

### Migrating an existing 0.0.x installation

NVIDIA does not support an in-place local 0.0.x-to-0.1.x package upgrade. The
ordinary Settings updater refuses that boundary; use a reviewed maintenance
window. On the Spark migrated on 2026-09-30, we:

1. Confirmed zero sandboxes and configured OpenShell providers, and archived
   the exact old ARM64 package, its checksum, gateway configuration, Docker
   volume definitions, TLS/encryption state, and a SQLite `.backup` in a
   mode-0700 recovery directory. Do not copy only a live SQLite database file.
2. Stopped the gateway, moved its 0.0.x state into the recovery directory,
   installed the preflighted schema-v2 `gateway.toml`, removed only the
   `openshell` package, and installed the reviewed 0.1.2 package. We did not
   remove Prime sessions, host workspaces, or model state.
3. Started the gateway, replaced the old `spark-local` *client registration*
   so its saved mTLS CA matched the newly generated gateway CA, copied that
   registration to `prime-runner`, and restored the global policy setting.
   `openshell gateway remove spark-local` affects only client metadata, not
   the running gateway.
4. Ran `provision-volumes.sh` to recreate only unlabeled Docker *definitions*
   with workspace-`default` admission labels. It verifies the original host
   path and refuses unexpected labels or a volume still attached to a
   container; backing directories and their contents remain in place.
5. Verified owner and runner status, then created/executed/deleted a restricted
   Prime task sandbox and a separate HTML5 KVM/Chromium sandbox. Both passed
   without contacting a BMC. Finally, the updater recorded 0.1.2 as current.

For rollback, stop the gateway, restore the archived 0.0.116 package, schema-v1
config, state directory, and both client registrations, then start the old
gateway. Keep the recovery directory private because it contains mTLS keys
and gateway encryption material. Never run `apt autoremove` as part of this
migration; it may target unrelated kernel and NVIDIA packages.
