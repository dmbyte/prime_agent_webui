# Website login, API connections and adapter review

Activated on the reference Spark on 2026-11-30. The release suite passes592
tests on development host and Spark. Real Chromium fixtures pass owner review,
private synthetic login and redaction; the actual OpenShell worker loads and
captures TikTok's public password sign-in page without submitting a login.
No live TikTok credential authentication has been performed by these checks.

TikTok and other public sites use **Website login**, independently of BMC/IPMI.
Save a Username and password credential with `tiktok.com` as its site. Prime's
CredentialWorkflow discovers it, requests access and keeps the task running
while **Review connection request** appears in the WebUI. The owner reviews the
credential, HTTPS destination, additional login/resource hosts and task/project
scope. **Approve connection** creates access; **Deny connection** grants nothing.
No connection is created merely by saving a credential or discovering a match.

TikTok's canonical target is `https://www.tiktok.com`, starting at its
[email/username login page](https://www.tiktok.com/login/phone-or-email/email).
Its explicitly listed regional login and CDN hosts are shown for review. There
are no wildcard domains, BMC-only private-IP restrictions or implicit Google
sign-in permissions. Generic websites default to their exact public HTTPS host.
Installed Website login supports manual creation in **My connections** too.

## Prime can propose what an adapter needs

If the site or API needs another configuration, Prime calls
`CredentialWorkflow.propose_adapter(step, credential_key, definition)`.
The WebUI displays **Review proposed adapter definition and connection** with:

- Intended service and purpose, HTTPS origin and authentication type.
- Website login path, navigation/authentication/resource hosts, optional form selectors.
- Or HTTP API header, fixed methods/paths and selected JSON response fields.
- Credential choice, certificate policy, task and proposed access scope.

One owner decision reviews the definition **and** credential use/connection
creation. Approval saves a private reusable definition and creates the scoped
connection. Denial saves neither. Definitions alone grant no access to any other
credential, task or user. The default connection is for the requesting running
task; the owner may instead select its project for 24 hours. Manual user-wide
grants remain explicit. Changing a definition creates a different requirement;
it cannot silently broaden existing connections. Credential changes invalidate
referring connections and sessions. A stopped task cannot approve a stale request.

Definitions configure two fixed, installed runtimes; they are **not executable
code, a package installer, arbitrary shell access or permission to implement a
new runtime inside a task**. Supported methods are website username/password,
and HTTP Basic, API-key X-header or bearer authentication. SSH, OAuth token
exchange and client-certificate execution still require their own implementation.
See the [agent proposal schema and examples](../deploy/spark/prime/skills/prime-workflows/references/adapter-proposals.md).

## Execution and limits

Website connections launch a separate empty OpenShell browser, with no task/home
mounts or shared cookies. Open does not log in; the fixed login operation submits
the saved password internally once. No raw passwords, cookies, browser storage or
arbitrary JavaScript API are exposed to the model. Page text is redacted and
input fields/known credential text are masked in screenshots. HTTPS destinations
resolve to public IPv4 addresses pinned in OpenShell network policy. Private,
loopback and metadata-service addresses, alternate ports and unapproved redirects
are denied. A saved owner-selected certificate exception is honored only for
that connection. Keep both the host and gateway state protected.

Login submission does not prove successful authentication. TikTok can require
CAPTCHA/MFA, refuse automation or change regional resources. The worker returns
page/blocked-host evidence and does not bypass verification or repeatedly submit
the password. A changed host/form definition requires owner review. This feature
does not promise every site's login will succeed or provide an interactive human
takeover window. Test login/capture before assuming analytics are accessible.

Website views and approved-host navigation are available after connection
approval. Clicks and text input require separate exact-action approval identifying
the page/control and text. Stale views and replayed actions are rejected. Never
send secrets through ordinary text entry. Sessions expire within one hour, after
five minutes idle, or earlier task/grant expiry. Stopped/revoked/rotated access is
rechecked before and after operations and closes the session.

HTTP APIs use trusted-host, public-address-pinned HTTPS with no proxy inheritance,
redirects or cookies. GET returns only reviewed JSON field paths; sensitive keys
are filtered and known credential echoes are withheld. No selected fields means
status only. Responses are limited to64KiB; selected arrays100 entries/text4000
characters. POST/PUT/PATCH/DELETE require separate exact-action approval of method,
path and body; consume-before-send receipts prevent automatic replay. Publishing,
messaging, trading or other changes still need actual user intent. Credential use
does not authorize cloud transmission of account data.

## Installation and activation

Use the same trusted source revision for dashboard modules, credentials.js,
managed policy and published prime-workflows generation. `install.sh` copies all
dashboard modules; the managed-skill installer publishes the Website login
declaration from managed-credential-requirements.json. No new task image is
required: the fixed worker is streamed to the reviewed Chromium-capable
network-operations image already specified by PRIME_CONNECTION_IMAGE_MANIFEST.
Inventory publication includes helpers installed only in the trusted shared
generation, even when they have no personal skill-directory copy. Both the
helper files and global credential requirement must be present after an update.

Complete the [connection runtime setup](connections.md) and
[credential discovery activation](user-credentials.md)
first. Preserve the existing protected capability, approval and runtime directories.
The auth service also needs its existing write access to its configuration root
for the new encrypted `adapter-definitions/` store; tasks and the broker cannot
write approved definitions. Back up that store with the matching key and existing
vaults. Never overwrite newer user data when rolling back code.

While all users/tasks and connection browsers are idle, install this drop-in for
**prime-auth**, **prime-dashboard-api** and **prime-connection-broker** user services:

```ini
[Service]
Environment=PRIME_CONNECTION_WEBSITES_ENABLED=1
```

Existing `PRIME_CONNECTIONS_ENABLED=1` and
`PRIME_CONNECTION_DISCOVERY_ENABLED=1` are also required. Internet or Full network
access and tools enabled are required; Network operations/BMC privileges are not.
Reload user units and restart those three services under the maintenance guard.
Do not restart an active task or the model. New tasks get the current helper and
discovery capability. Previously failed TikTok requests contain no valid approval;
use a fresh authorized task after activation rather than replaying those IDs.

Validation: `scripts/validate-release.sh`, `validate-credentials-ui.py` and
`validate-website-worker.py` use synthetic credentials. The latter needs
Playwright/Chromium and accepts PRIME_TEST_CHROME for a local executable. A
synthetic pass is not evidence of a real TikTok account login. No live credential
use is performed merely by installation, activation or automated tests.
