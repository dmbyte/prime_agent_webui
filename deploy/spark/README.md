# DGX Spark deployment

This tree is the reviewable source for the `main` Spark profile.
Secrets are intentionally absent. Qwen is both orchestrator and implementation
model; Nemotron service/model artifacts are retained but disabled on migrated
systems. A new installation needs only Qwen, not both engines.

The active model API binds only to `127.0.0.1:30001`. Prime defaults to
`spark-qwen/qwen3.8-flash-next` using the reviewed FP4 GB10/b12x runtime,
adaptive effort and 262,144 context tokens. See the
[exact FP4 installation and rollback profile](vllm-qwen38/README.md) for pinned
weights, runtime, cache precision and memory limits. IQ4_XS/Q8 is the retained
alternative, not the active default. See the
[root comparison](../../README.md#why-one-qwen-model-instead-of-two-local-models)
for measured accuracy/performance and concurrency tradeoffs.

## Production install sequence

Start from a clean checkout of `main` on the DGX Spark owner
account. The `v0.5.47` release tag has older dual-model defaults; it is not this
branch. Source/model artifacts for the pinned Qwen runtime must be staged first.

1. Run the repository-root installer to install the WebUI, private TLS, Nginx,
   local authentication, and user services.
2. On an existing dual-model installation, back up Qwen config/start script,
   stop and disable Nemotron, and set its Docker restart policy to `no`.
   Retain its artifacts. Skip Nemotron entirely on fresh installations.
3. Install the reviewed FP4 runtime from `deploy/spark/vllm-qwen38/README.md`
   and confirm `http://127.0.0.1:30001/v1/models` responds. Keep the IQ4 runtime
   stopped if retained for rollback; the two use the same endpoint.
4. Copy `deploy/spark/prime/models.json` and
   `deploy/spark/prime/settings.json` into `~/.prime/agent/` so the WebUI and
   Prime default to Qwen/Auto on a fresh installation. On an existing install,
   run `configure-qwen-only.py` instead to preserve unrelated settings/providers.
5. Install OpenShell with `deploy/spark/openshell/install.sh`. The installer
   validates the pinned upstream package, provisions `prime-runner`, installs
   the model gateway and task broker, builds the six approved Docker images,
   provisions per-user volumes, installs the reviewed BMC/hosting skills, and verifies
   `prime-runner` gateway access.
6. Run `deploy/spark/prime/install-skills.sh` to install the pinned 366-skill
   NVIDIA catalog for global, lazy-routed use. The command also refreshes the
   bundled managed skills and retains replaced content in recovery storage.
7. Restart `prime-dashboard-api.service` and run `deploy/spark/prime/validate.sh`.

The expected steady state is:

- `prime-dashboard-api`, `prime-web`, `prime-model-gateway`,
  `prime-runner-broker`, and `openshell-gateway` active.
- `vllm-nemotron35` stopped/disabled (or absent on a new install).
- `vllm-qwen38` active on `127.0.0.1:30001`; `llama-qwen38` stopped if retained.
- `prime-kvm-broker` and `prime-hosting-broker` active; their dedicated service
  sandboxes are created only on demand. Hosting exposes only explicitly staged
  public content over LAN HTTP; see [hosting controls](../../docs/lan-web-hosting.md).
- Browser access only through authenticated HTTPS on the private LAN/VPN
  address.

Launch the configured workspace with `prime-dgx`. Prime is pinned at the
installed version until an update is deliberately reviewed and validated.

WebUI tasks run as ephemeral NVIDIA OpenShell sandboxes through the local Docker
driver. The deployment pins OpenShell `0.1.6`, applies hard Landlock
enforcement, starts with an empty direct-network policy, and carries the chosen
egress through the existing per-user Unix-socket broker. Prime state, workspace,
and gateway directories are exposed through pre-provisioned local-driver Docker
volumes; approved local files/directories use read-only subpaths of four
pre-provisioned sharing-root volumes. Install or refresh
the upstream runtime with `deploy/spark/openshell/install.sh`; that script
creates the Prime runner, protected per-user storage, model gateway, broker, and
OpenShell image set.

The authenticated sidebar also supports collapsible owner-scoped Projects and
Chats sections. A project groups independent Prime conversations and supplies
shared instructions plus selected uploaded sources and default
sandbox/tool/network/proposal/local-path controls. New project chats copy those
defaults and can then override them independently. Existing conversations can be
promoted into a new project, or added to an existing project while preserving
that project's defaults, from either the boxed `...` button beside each sidebar
chat or the chat header's **Add to project** / **Move project** button.
Conversation controls remain visible below the chat header and persist for the
whole chat. Source copies are refreshed lazily
beneath the owner's mounted Prime state and are read-only under the OpenShell
filesystem policy. Deleting a project detaches its conversations instead of
deleting them.

Install dashboard static files with
`deploy/spark/dashboard/install-static.sh`. HTML belongs in the web root while
JavaScript and CSS belong in `/var/www/prime-agent/assets/`; placing assets in
the web root leaves the login page visible but nonfunctional.

`prime-web.service` provides a browser terminal on Spark loopback port 7681.

Before the system task broker starts, `prime-runner-recover` restores the
WebUI ACLs on protected conversations, skills, project sources, recovery data,
and task workspaces. This makes an abrupt shutdown during a task recoverable:
Prime may have tightened the parent ACL immediately before power was lost, but
the next broker start repairs it before the dashboard reads the chat catalog.

The OpenShell installer compares Codex OAuth expiry times before synchronizing
the host credential into the isolated gateway. It never replaces a newer
gateway credential with an older host copy, because OAuth refresh tokens rotate
and replaying an already-used copy requires a fresh `/login`. A credential
failure is reported in task activity as a sign-in problem instead of an opaque
model-gateway 502; the local Qwen route remains available.
Nginx exposes it at `https://172.16.253.231:8443` with session authentication
and allows only private LAN/VPN source ranges. The session broker validates a
dedicated WebUI password against a mode-0600 salted scrypt record; it does not
use PAM or the Linux account password. The portable installer installs
`set_web_password.py` as `~/.local/bin/prime-web-password`. Run that command
interactively as the non-root WebUI owner, then restart
`prime-auth.service`; never run the password tool with `sudo`. The account name
is used only as the initial WebUI username, not as a system-authentication source.
The ttyd backend remains loopback-only.
Nginx validates WebSocket origins against the approved HTTPS hostnames before
proxying; ttyd's backend-origin check is disabled because it cannot see through
the reverse proxy correctly.

`nginx-prime-address-wait.conf` replaces Nginx's preflight sequence so it waits
up to 120 seconds for the private LAN address before validating its explicit
binds. Install it as `/etc/systemd/system/nginx.service.d/prime-address-wait.conf`
and install `prime-wait-address` as `/usr/local/sbin/prime-wait-address`.
