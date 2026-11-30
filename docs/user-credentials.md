# Per-user target and skill credentials

## Create a credential without an installed skill

Open **Settings → My credentials → New credential**. Enter a name, **Site / app /
host**, and **Description of site / app / purpose**, then choose username/password,
API key, bearer/access token, SSH private key (optional username/passphrase), OAuth
client ID/secret, client certificate/private key, or other secret. Multiline key
and certificate text is preserved. Storage does not validate a key against a
server, perform OAuth sign-in/refresh, or configure a cloud inference provider.

Names, site and descriptions are owner-visible metadata used for agent matching;
never put secrets in them. All authentication fields, including usernames and
client IDs, are encrypted and never returned to the browser/model. Blank fields
on edit retain values; optional saved fields have an explicit clear checkbox.
Authentication type cannot be changed in place: create a new entry instead.
There are at most 64 general entries per user, 8192 UTF-8 bytes per secret field,
80 characters per name, 300 per site/app and 500 per description. Existing
skill-specific and reusable BMC entries remain intact under the collapsed
**Previously saved credentials** section. Empty BMC/IPMI requirement forms and
the separate BMC creation/import buttons are no longer shown. Reviewed adapter
definitions remain installed for discovery and approvals. Delete removes the local entry and revokes its connections,
not the credential at the remote provider or in backups.

## Agent discovery and approval

With `PRIME_CONNECTION_DISCOVERY_ENABLED=1` on auth, dashboard API and connection
broker, eligible newly started tasks can search their owner's metadata by site,
app or purpose and authentication type. They receive up to five likely matches
and compatible reviewed requirements, **never secret values**. Private project
requirements from another project are excluded. User-wide general entries can
be matched from that user's eligible tasks. Matching is lexical, not proof that
a login is valid; ambiguous targets require clarification.

The agent requests a specific credential/requirement pair. A **Review credential
access** notice appears in the WebUI (within about ten seconds while visible);
**Settings → My connections** shows the name, destination, tool operations,
transport, saved certificate exception, IPMI cipher and expiry. Only the signed-in
owner can approve or deny with session-bound CSRF protection. The default is
**this running task only**; an owned project can instead be approved for **24
hours**. This is not a persistent whole-chat scope. No automatic user-wide grant.

Approval creates the connection and unlocks it for that requesting task without
a restart. Other already-running tasks gain nothing; new eligible tasks can use
a project grant. Permission does not execute a remote operation and does not
approve console input, media/boot/power changes, publishing, trading or cloud
data sharing. Exact-action gates still apply. The agent must report pending
access and use the bounded `wait_for_access` helper to keep the task alive during
review (up to ten minutes, five-second status checks, no repeated inference).
Ending the task invalidates its request. Resuming an already-ended task or
notification delivery outside an open WebUI is not implemented.

Requests expire after at most ten minutes and bind task capability, credential
revision, reviewed requirement, endpoint and compatibility settings. Rotation,
deletion, disabled skills/accounts, changed scope or stopped/restarted tasks
invalidate access. Denied/expired requests do not create connections. A crash
while creating leaves a retained `creating` state, not an automatic retry; the
owner must inspect the connection list. Records share the protected approval
directory using a separate namespace. The broker can propose but only the auth
service creates connections. No credential contents enter those records.

Currently connectable general entries:

- Username/password for public HTTPS websites, including TikTok: Website login
  in a private browser, with owner-reviewed login/resource destinations. This is
  independent of the private-IP BMC adapter. Internet/Full access is required.
- Owner-reviewed HTTP API definitions: Basic username/password, API keys in
  X- headers or bearer tokens, fixed methods/paths and selected JSON fields.
  Prime may submit an adapter proposal and its connection for approval; it
  cannot install arbitrary code or authorize its own credential use.
- API key or bearer token with site exactly `github.com`, `api.github.com`,
  `https://github.com` or `https://api.github.com`: reviewed GitHub read-only adapter.
- Username/password with site a private IPv4 address or exact private IPv4 HTTPS origin on port 443:
  existing reviewed BMC adapters. Saved password entries have **Connection
  compatibility → IPMI cipher suite** for an explicit legacy choice.
  Certificate exceptions remain owner-selected; an HTTP
  approval proposes Direct trusted broker if the saved exception requires it.
- SSH keys, OAuth client credentials, client certificates and other secrets:
  searchable encrypted storage, **integration pending**. No arbitrary SSH,
  OAuth exchange or raw secret-retrieval API is provided.

An enabled reviewed skill requirement and compatible task/network policy are
still required. A guessed service name cannot send a token to another host.
The [lazy helper reference](../deploy/spark/prime/skills/prime-workflows/references/credentials.md)
documents discovery, retained requests and status calls. Metadata stays local;
credential discovery is not authorization to forward it to cloud providers.

## Reusable target logins

For new BMC/IPMI logins use **Settings → My credentials → New credential →
Username and password**. Set Site / app / host to a private IPv4 address,
such as `192.168.1.20` or `https://192.168.1.20`. A bare address is interpreted
as HTTPS on port 443; it does not enable HTTP, DNS names or other ports.
The approved endpoint is displayed in full before saving. Prime discovers that entry and asks for
permission to create the appropriate connection. Manual connection setup remains
available under **My connections**. Browser, KVM, Redfish and IPMI references can
share the same encrypted record, not separate password copies. Only reviewed,
enabled adapters can run; saving a credential grants no task access.

**My connections** lists saved credentials even when no compatible integration
is installed. Selecting one explains why Add connection is unavailable instead
of silently hiding the entry. Prime can propose a supported website/API definition
for your review instead of treating a hostname as a BMC or guessing a requirement.
Storage alone still grants no access. See [website and API review](website-connections.md).
For an eligible running task, Prime can request a connection: the **Review
connection request** notice opens its proposed target, operations and scope.
Choose **Approve connection** to create it, or **Deny connection** to grant no
access. The default scope is this running task; current-project access for
24 hours is optional. Approval does not authorize separate console or power actions.

Each connection still has independent enablement, expiry, project scope and
reviewed operations. Disabling a skill removes its access, without destroying
the target used by other tools. Password, target or certificate-policy changes
invalidate **all** connections/sessions referring to that credential; renew the
desired connections and start a new task. Deletion likewise revokes every
reference. One credential cannot silently authenticate to a different endpoint.

Existing skill-specific and reusable target entries remain usable and editable
under **Previously saved credentials**. The old save/import API remains for
backward compatibility, but has no separate creation button in Settings. Nothing
is copied, deleted or migrated automatically. Reviewed requirement identities
and existing grants are unchanged; project-only entries do not become user-wide.
This is per-user reuse, not credential sharing between accounts. Target name and
address are visible to the owner; usernames/passwords are never returned.

Saved username/password entries and older reusable targets have an **IPMI cipher
suite** setting under **Connection compatibility**: 17 (SHA-256/AES) by
default, or an explicit legacy 3 (SHA-1/AES) compatibility choice. Use 3 only for
known older hardware on a controlled network; there is no automatic downgrade.
This is separate from TLS verification and cannot be set by a task. Changing it
revokes all referring grants; renew connections before starting a new task.
Older clients that omit the setting preserve its saved value. Other general
authentication types cannot set it. Legacy skill-specific records stay at17;
use a new general password entry if an explicit compatibility choice is needed.

## Skill-specific requirements

This branch adds **Settings → My credentials**. Saving is not automatic runtime
credential injection. A separately gated **My connections** pilot can consume
reviewed GitHub/Redfish requirements through bounded local read-only operations.
The read-only pilot, native OpenShell HTTP and isolated browser/KVM/IPMI/SOL
adapters are activated on the reference Spark; actual device compatibility varies.
See [connection extensions](connection-extensions.md). Other tools still show
**tool integration pending**. See [connections](connections.md).
Do not claim a connection is tested or operational merely because it is Saved.

## User workflow

When an installed/enabled skill declares credentials, its reviewed fields appear
for the signed-in user, except dedicated BMC/IPMI setup cards: those use the
general credential flow above. Their declarations remain available to connection
discovery and authorization. Project-only skills appear when selected in an owned
project. Enter the required values and save. Blank fields preserve existing
values; nonblank entries replace them. Saved values are never displayed or sent
back to the browser. Delete removes the local record, not the credential at the
remote service. Rotate/revoke a compromised credential at that service too.

Each credential also has **Ignore certificate errors**, off by default. This is
an owner-scoped encrypted setting, not a global switch or a field supplied by the
agent. It skips certificate expiry, hostname and CA-chain validation for direct
HTTP connections and the private browser/KVM adapters. An impersonating
server could receive your credentials; use it only for an endpoint you trust on
a controlled network. It does not enable old TLS protocols, weak ciphers, HTTP
downgrades, redirects or access to another target. Some obsolete servers can
still fail their TLS handshake.
The checkbox and direct-transport support are live on the reference Spark.
The private browser/KVM adapters are enabled with an explicit adapter allowlist.

Save with the checkbox selected or cleared; blank password fields retain the
existing values. Changing this setting changes the credential revision and
invalidates existing grants/sessions. Renew the corresponding My connections
entry and start a new task. Existing records default to verification; older
clients that omit the setting preserve your saved choice. No existing account's
setting is automatically enabled by an update.

Prime's native OpenShell HTTP adapter does not implement this exception: it
rejects the request clearly before creating a provider and never silently falls
back to direct transport. The inspected proxy verifies upstream TLS independently
of its worker. Select **Direct trusted broker** under the connection's **HTTP
credential transport** explicitly when the saved exception is needed. IPMI/SOL
does not use TLS, so this setting does not affect its independently selected cipher.
Tools not integrated with saved credentials are not changed by this setting.

Disabling/removing a skill removes its active requirements. Existing saved entries
remain as inactive, delete-only records so users can clean them up. Changes to a
declaration create a new requirement rather than silently reusing old secrets.
Deleting a WebUI account removes its vault record before its username can be
reused. Disabling an account blocks access but retains its encrypted record.

Each user has independent values, even for the same skill/project requirement.
Neither project metadata, chat exports, skill ZIPs nor browser storage hold these
values. Do not paste credentials into chat or put them in a skill declaration.
There is no administrator web API for revealing another user's values.

## Declare a requirement

An uploaded skill ZIP can contain `credential-requirements.json` beside SKILL.md:

```json
{
  "version": 1,
  "credentials": [{
    "id": "service-login",
    "label": "Service account",
    "description": "A token for this service; use minimum required permissions.",
    "fields": [
      {"id": "username", "label": "Username", "required": true},
      {"id": "token", "label": "Access token", "required": true}
    ]
  }]
}
```

All fields are treated as secrets. No defaults, environment-variable destinations,
scripts, arbitrary URLs for fetching secrets, or automatic grants are accepted.
Limits: 16 credential groups per skill, 8 fields per group, 8192 UTF-8 bytes per
value and a 70,000-byte save request. IDs are lowercase identifiers, not paths.

Requirements are captured when the archive is submitted, displayed in the
administrator's review queue and enabled only after approval. The archive hash
is rechecked before installation. The auth service reads reviewed metadata,
never live task-writable skill files. The managed skill installer publishes
requirements in its metadata inventory; NVIDIA catalog manifests can carry the
same schema. Built-in BMC setup declarations are supplied separately in
`deploy/spark/prime/managed-credential-requirements.json`, without changing pinned
task images. Browser/KVM declarations require explicit grants. The management declaration
now advertises the `redfish-readonly` adapter; it does not enable IPMI/SOL,
browser login or server mutations. Adding this reviewed adapter changes the
requirement identity: old values become inactive and are not silently reused.
Resave under the new requirement, then explicitly create a scoped connection.

Personal inventories are owner-scoped. The installer publishes the
legacy `.prime/agent/skill-inventory.json`. A multi-user provisioner can publish
individual snapshots in `.prime/agent/skill-inventories/USERNAME.json` under the
WebUI service account's home; each file must identify that owner. Do not read
another user's inventory as a fallback. Uploaded, reviewed skills already use
the owner-scoped shared metadata catalog. A tool needs a reviewed skill/package
declaration; credentials are not inferred from free-form model text or all tools
on PATH. The managed publisher additionally writes a protected
`.prime/agent/global-credential-inventory.json` containing only installed,
distribution-managed built-ins with reviewed bundled declarations. These fields
are available to every WebUI user, including new accounts; values remain private
per user. Personal skill manifests are never copied into this global catalog.

## Storage and security boundary

The auth service, not the general dashboard API, handles `/auth/credentials`.
Every operation validates the actual login cookie and enabled user record; writes
also require that session's CSRF token. Forwarded user/role headers and JSON owner
overrides cannot select a vault. Responses expose only field/status metadata.
The feature fails closed unless `PRIME_CREDENTIALS_ENABLED=1` is explicitly set.

Files live in `skill-vault/` beside `web-auth.json`, normally
`~/.config/prime-agent/skill-vault/`. AES-256-GCM encrypts each user's payload with
a fresh random nonce and user-bound authenticated data. The directory is 0700;
master key and encrypted files are 0600. Symlinks, wrong ownership, unsafe modes,
corruption and missing keys fail closed. Writes are atomic and serialized within
the single auth service. Do not run multiple auth writers on the same vault.

Back up the key and encrypted records together into protected backup storage.
Never regenerate a missing key over existing data. Encryption does not protect
against root or the compromised host service account: that account holds the
key. This is not an external KMS, HSM, or protection from trusted host admins.
Deleting records does not erase old backups or revoke provider credentials.

The Advanced console is the shared host account, so both `/terminal/` and
`/terminal/ws` must enforce `/auth/check-admin` through the internal Nginx admin
check. Hiding a button is not sufficient. Ordinary users cannot be given this
host console while claiming cross-user credential isolation. Native/host agents
running as the service account are also trusted, unlike isolated OpenShell tasks.

## Installation / activation

The reference Spark's credential setup and read-only connection pilot were
activated in an idle window on October 24, 2026. Other installations still require
the explicit checks below. Keep active work running.
For a new installation, the root installer adds the distribution's
`python3-cryptography`, installs the protected console routes, and enables the
feature in the generated auth unit. With `--skip-packages`, install the dependency
for the service's `/usr/bin/python3` first; preflight checks it.

For an existing installation, schedule an idle maintenance window:

1. Preserve existing auth configuration, Nginx configuration and protected vault
   if present. Never copy real credentials into the repository.
2. Install the updated dashboard/auth Python modules and credentials.js asset.
   The normal WebUI updater copies them and requires cryptography, but does not
   automatically enable the feature or rewrite a customized Nginx configuration.
3. Merge the internal `/_auth_admin_check` location and both terminal guards from
   the reviewed Nginx template. Check `nginx -t`, reload, and verify a normal user
   is denied both the terminal page and WebSocket while an administrator succeeds.
4. Publish reviewed skill requirements with the managed installer or the normal
   upload/review flow. Do not execute unreviewed packages to discover credentials.
5. Only then set `PRIME_CREDENTIALS_ENABLED=1` in a prime-auth.service drop-in,
   reload the user service configuration and restart the auth service. Confirm
   persistence across reload and isolation with two test accounts.

Existing model-provider credentials and OAuth sessions are not migrated or
changed. This feature does not approve cloud inference or replace the independent
no-training approval policy. OAuth login/refresh and credential sharing are
follow-up work; multiple separately scoped named connections are supported. The
read-only connection pilot is activated separately, never by saving credentials.
Credential replacement/deletion invalidates its existing connections; resave the
connection to consent to the new credential revision, then start a new task (or
explicitly approve a fresh compatible access request in a discovery-enabled task).

### Activating credential discovery on an existing installation

General credential creation uses the existing credential feature gate. Discovery
is a separate opt-in, off by default. Stage matched `auth.py`,
`skill_credentials.py`, `connections.py`, `connection_access.py`,
`connection_approvals.py`, `connection_sessions.py` and `credentials.js`; publish
the JS asset, managed policy and updated shared skills. Normal installers/updaters
copy these files; they do not automatically enable discovery or migrate secrets.
Keep previous source/static/policy/registry pointers for rollback.

After the base connection runtime and protected approval directory from
[private connections](connection-extensions.md) are configured, add to **auth,
dashboard API and connection broker** user service drop-ins:

```ini
[Service]
Environment=PRIME_CONNECTION_DISCOVERY_ENABLED=1
```

The broker uses its existing `ReadWritePaths=%h/.config/prime-agent/connection-approvals`
exception. Do not give it vault/connection-store write access or give tasks access
to any host credential directory. Activate/restart the three matched services
only with exclusive maintenance admission and all-user task/sandbox/model idle
checks. No model/gateway restart, image rebuild or new upstream authentication
is required. Existing in-flight capabilities never gain discovery retroactively.
Disabling discovery blocks new proposals/current-task additions; it does not
delete already approved project connections. Revoke those explicitly in Settings.
Rollback matched source/assets/policy while idle; preserve newer vault data and
approval records. Older UI versions cannot edit general entries.

## Verification

`bash scripts/validate-release.sh` includes vault/auth/manifest regressions and
JavaScript syntax checks. Use a virtual environment with cryptography if the
developer machine lacks the service dependency.

`python deploy/spark/dashboard/validate-credentials-ui.py` runs a real browser,
real HTTP auth handler and encrypted store against synthetic users on localhost.
It requires Playwright; `PRIME_TEST_CHROME` optionally selects a Chromium binary.
It uses a temporary browser profile and never logs in to production or calls a
model/BMC. Test credentials are synthetic and the temporary store is removed.
