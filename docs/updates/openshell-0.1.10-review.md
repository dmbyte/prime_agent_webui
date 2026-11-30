# OpenShell 0.1.6 → 0.1.10 compatibility review

Reviewed November 30, 2026. **Keep the deployed 0.1.6 pin until runtime qualification passes.** No definite incompatibility was reproduced by the offline checks, but this is not yet a qualified upgrade. The candidate was extracted into a staging directory; it was not installed and the gateway was not restarted.

## Verified deployment and candidate checks

- Spark: ARM64, OpenShell 0.1.6, Docker Engine 29.6.2; Docker compute driver, local immutable Prime task images and host-backed workspaces. No Helm/Kubernetes or Podman deployment.
- Latest stable upstream: [OpenShell 0.1.10](https://github.com/ai-openshell/openshell/releases/tag/v0.1.10), published November 24, 2026. The repository is now `ai-openshell/openshell`; the historical NVIDIA API URL redirects.
- Candidate ARM64 Debian package SHA-256 matches the release asset digest: `6df9429e13ac5a66569bb8a2e87de0e093a4a111cfbcb2217c08e445e81e8ea5`.
- Extracted candidate `openshell --version` succeeds on the Spark. Candidate `openshell-gateway config preflight -- --config <deployed gateway.toml>` accepts the deployed configuration without starting a service. Candidate `openshell policy lint <generated task policy>` accepts a deployed generated policy offline.
- The deployed Admin review completed through the authenticated API using local `qwen3.8-flash-next`, with all four intervening release notes and an untruncated saved report. Its recommendation is also **hold pending qualification**; this is model advice, not an additional runtime test.
- These checks do **not** test image retrieval, driver/supervisor startup, credential forwarding, runtime filesystem enforcement, task completion, browser/KVM/SOL, or rollback of gateway state.

## Changes that need qualification

| Change | Relevance to Prime | Required check before promotion |
| --- | --- | --- |
| [0.1.7](https://github.com/ai-openshell/openshell/releases/tag/v0.1.7) emits OCSF 1.8 only; [0.1.8](https://github.com/ai-openshell/openshell/releases/tag/v0.1.8) and [0.1.9](https://github.com/ai-openshell/openshell/releases/tag/v0.1.9) change audit attribution/events | The inspected gateway has no old OCSF schema override. External collectors or untested parsers may still assume older event fields. | Confirm diagnostics still identify the right task, user and sandbox; qualify external collectors separately. |
| 0.1.8 tightens static credential placement | Prime's native Redfish/GitHub adapters use Authorization Basic/Bearer, which remains the supported default. Custom header/query/body placements would need explicit catalog metadata. | Read-only native credential operation with a synthetic credential; verify no credential enters task/model output. Upgrade gateway before supervisors. |
| 0.1.8 rejects HTTP Upgrade on REST endpoints | Private HTML5 console policy uses raw TLS passthrough, not REST endpoint enforcement. That avoids the documented REST restriction, but actual WebSocket/login behavior is untested on the candidate. | Browser login and console capture, session survival/close, no power or boot changes. |
| 0.1.8 rejects filesystem policy paths through symlinks in writable workspaces | Prime has already replaced `/dev/ptmx` with `/dev/pts`; per-user/project paths and shared resources still need launch coverage. | Create/resume tasks for all profiles, shared skills, project assets and host workspace writes. Lint alone cannot prove filesystem enforcement. |
| 0.1.9 wildcard policies no longer authorize private IP literals by themselves | Inspected BMC native/browser adapters already use exact hosts and `/32` allowed IPs; generated main task policy starts with no direct network grants. | Verify approved private BMC access succeeds and unapproved targets remain denied; test public website policy separately. Do not restore broad wildcards to hide a failure. |
| 0.1.10 moves default images to `quay.io/ai-openshell` | Local Prime images remain pinned, but default supervisor image pulls and registry reachability still matter. | Verify candidate supervisor/driver image retrieval, image provenance and matched component versions in an isolated gateway. |
| 0.1.10 changes app-origin routing and Helm defaults | The deployed Docker gateway does not enable the optional supervisor application listener. Helm/Kubernetes changes do not directly apply. | Check the independent Prime LAN hosting broker's externally reachable URL and a sample hosted resource. |

## Qualification and rollback plan

Use a separate candidate gateway, separate state/database, separate ports and disposable synthetic task volumes. Do not point the candidate at the production gateway database. Exercise generated policies, sandbox lifecycle, local inference, persistent chat results, skills, signed multi-user access, credential approvals/forwarding, public browser and private console capture. Compare failed-task recovery and cleanup against 0.1.6. Live BMC tests require an explicitly authorized target and read-only scope.

Before a production upgrade, preserve the old package, gateway configuration, database/state and image references; verify the restore procedure against an isolated copy. A package downgrade alone may not reverse database migrations. Review each intervening release's upgrade notes and required driver/supervisor ordering. Only then update `deploy/spark/openshell/release.json` and its exact asset/checksum, with the installer, tests and documentation in the same change.

## Admin model review

Software updates live in **Admin → Software updates**. Each component has **Check compatibility with local model**, alongside its existing update button. The check collects the requested public release notes and a small deployment contract plus fingerprints of installed integration files. It uses the existing loopback Qwen server; it sends no chats, credentials, logs, environment contents or configuration contents to any model, and uses no cloud provider.

The review waits for tasks, OpenShell sandboxes/consoles and local inference to be idle. During inference it holds the existing admission guard, so new task starts may briefly ask the user to retry. It never stops existing work. One review is allowed at a time; after 24 hours without an idle window it fails rather than silently remaining queued indefinitely. The local model request has a 180-second timeout.

Reports persist in `~/.prime/agent/update-reviews/` and remain visible after a reload. A service restart marks unfinished work interrupted; request another check. Changed integration fingerprints, installed versions or release targets mark displayed reports outdated. The UI identifies partial release history or truncated notes/output. Missing evidence/model access produces a failed review, not a compatibility pass.

The report is **advisory**. It cannot execute tools, alter the reviewed manifest, install a package or unlock an update. OpenShell 0.1.10 therefore remains blocked even if a model recommends it. Existing signed-session, administrator and CSRF checks protect both review endpoints.
