#!/usr/bin/env bash
set -euo pipefail

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$root"

required=(
  README.md
  install.sh
  docs/prime-webui-sample.jpg
  deploy/spark/dashboard/api.py
  deploy/spark/dashboard/api_v2.py
  deploy/spark/dashboard/update_compatibility.py
  deploy/spark/dashboard/app-v2.js
  deploy/spark/dashboard/task-timer.js
  deploy/spark/dashboard/timeout-controls.js
  deploy/spark/dashboard/task-timer.css
  deploy/spark/dashboard/auth.py
  deploy/spark/dashboard/skill_credentials.py
  deploy/spark/dashboard/connection_access.py
  deploy/spark/dashboard/connection_definitions.py
  deploy/spark/dashboard/connection_websites.py
  deploy/spark/dashboard/connection_website_worker.py
  docs/website-connections.md
  deploy/spark/dashboard/connections.py
  deploy/spark/dashboard/connection_broker.py
  deploy/spark/dashboard/connection_native.py
  deploy/spark/dashboard/runtime_maintenance.py
  deploy/spark/openshell/release.json
  deploy/spark/openshell/install-update-guards.sh
  deploy/spark/update/verify-openshell.py
  deploy/spark/dashboard/connection_http_worker.py
  deploy/spark/dashboard/connection_approvals.py
  deploy/spark/dashboard/connection_installation.py
  deploy/spark/dashboard/test_installation_controls.py
  deploy/spark/dashboard/connection_sessions.py
  deploy/spark/dashboard/connection_browser.py
  deploy/spark/dashboard/connection_browser_worker.py
  deploy/spark/dashboard/connection_sol.py
  deploy/spark/systemd/prime-connection-broker.service
  deploy/spark/dashboard/credentials.js
  deploy/spark/prime/managed-credential-requirements.json
  deploy/spark/dashboard/index.html
  deploy/spark/dashboard/skill-governance.css
  deploy/spark/nginx/prime-agent.conf
  deploy/spark/nginx/prime-security.conf
  deploy/spark/update/update-prime-agent.sh
  deploy/spark/update/update-webui.sh
  deploy/spark/update/update-openshell.sh
  deploy/spark/container/Containerfile
  deploy/spark/container/install-user-codex-credential.sh
  deploy/spark/container/task_common.py
  deploy/spark/container/model_gateway.py
  deploy/spark/container/inference_policy.py
  deploy/spark/container/approve-inference-route.py
  deploy/spark/container/gateway_relay.py
  deploy/spark/container/console_feed.py
  deploy/spark/dashboard/console-viewer.html
  deploy/spark/dashboard/console-viewer.js
  deploy/spark/dashboard/console-viewer.css
  deploy/spark/container/kvm_broker.py
  deploy/spark/container/hosting_broker.py
  deploy/spark/container/hosting_auth.py
  deploy/spark/container/hosting_server.py
  deploy/spark/systemd/prime-hosting-broker.service
  deploy/spark/openshell/install-hosting.sh
  deploy/spark/prime/skills/lan-web-host/SKILL.md
  deploy/spark/prime/skills/prime-workflows/SKILL.md
  deploy/spark/prime/skills/prime-workflows/scripts/prime_workflows.py
  deploy/spark/prime/test_workflow_skill.py
  deploy/spark/dashboard/test_installation_snapshot.py
  deploy/spark/container/openshell_runner.py
  deploy/spark/container/runner_broker.py
  deploy/spark/container/volume_provisioner.py
  deploy/spark/systemd/prime-volume-provisioner.service
  deploy/spark/container/runner_client.py
  deploy/spark/container/runner_launch.py
  deploy/spark/container/shared_skills.py
  deploy/spark/container/runner_recover.py
  deploy/spark/systemd/prime-model-gateway.service
  deploy/spark/systemd/prime-runner-broker.service
  deploy/spark/systemd/prime-kvm-broker.service
  deploy/spark/openshell/gateway.toml
  deploy/spark/openshell/image-digests.json
  deploy/spark/openshell/install.sh
  deploy/spark/openshell/provision-volumes.sh
  deploy/spark/openshell/README.md
  deploy/spark/prime/install-skills.sh
  deploy/spark/prime/install-managed-skills.py
  deploy/spark/prime/test_managed_skills.py
  deploy/spark/prime/skills/bmc-headless-browser/SKILL.md
  deploy/spark/prime/skills/bmc-headless-browser/pyproject.toml
  deploy/spark/prime/skills/bmc-html5-kvm/SKILL.md
  deploy/spark/prime/skills/bmc-html5-kvm/pyproject.toml
  deploy/spark/prime/skills/bmc-html5-kvm/src/bmc_html5_kvm/__init__.py
  deploy/spark/prime/validate-prime-kvm-task.py
  deploy/spark/prime/skills/ipmi-redfish-bmc/SKILL.md
  deploy/spark/prime/skills/ipmi-redfish-bmc/pyproject.toml
  deploy/spark/prime/skills/prime-nvidia-catalog/SKILL.md
  deploy/spark/prime/skills/prime-nvidia-catalog/pyproject.toml
  deploy/spark/prime/AGENTS.managed.md
  deploy/spark/prime/configure-qwen-only.py
  deploy/spark/prime/validate-qwen-context.py
  deploy/spark/prime/validate-qwen-effort.mjs
  deploy/spark/prime/validate-qwen-task.py
  deploy/spark/prime/validate-user-runtime.py
  deploy/spark/prime/validate-runtime-inputs.py
  deploy/spark/vllm-nemotron35/README.md
  deploy/spark/llama-qwen38/README.md
  deploy/spark/llama-qwen38/build-image.sh
  deploy/spark/llama-qwen38/llama.env.template
  deploy/spark/llama-qwen38/start.sh
  deploy/spark/systemd/llama-qwen38.service
  deploy/spark/prime/migrate-qwen4-policies.py
  deploy/spark/systemd/vllm-qwen4.service
  deploy/spark/systemd/tensorfold-qwen4.service
  deploy/spark/tensorfold-qwen4/start.py
  deploy/spark/tensorfold-qwen4/build.sh
  deploy/spark/tensorfold-qwen4/runtime.env
  deploy/spark/tensorfold-qwen4/README.md
  deploy/spark/vllm-qwen4/start.py
  deploy/spark/vllm-qwen4/stage.py
  deploy/spark/vllm-qwen4/README.md
  deploy/spark/systemd/vllm-qwen38.service
  deploy/spark/vllm-qwen38/start.py
  deploy/spark/vllm-qwen38/README.md
  evals/spark/prepare_trial.py
  evals/spark/candidate.json
  docs/model-routing.md
  docs/reliable-tasks.md
  deploy/spark/dashboard/test_reliable_core.py
  deploy/spark/dashboard/validate-reliable-core-ui.py
  docs/user-credentials.md
  docs/connections.md
  deploy/spark/dashboard/validate-credentials-ui.py
  docs/releases/v0.5.47.md
)
for path in "${required[@]}"; do
  [[ -f $path ]] || { echo "Missing release file: $path" >&2; exit 1; }
done

bash -n install.sh deploy/spark/update/update-prime-agent.sh deploy/spark/update/update-webui.sh deploy/spark/update/update-openshell.sh \
  deploy/spark/container/install-user-codex-credential.sh \
  deploy/spark/prime/install-skills.sh \
  deploy/spark/openshell/install.sh deploy/spark/openshell/install-update-guards.sh deploy/spark/openshell/install-hosting.sh deploy/spark/openshell/provision-volumes.sh \
  deploy/spark/container/prime-container-entrypoint.sh
bash -n deploy/spark/tensorfold-qwen4/build.sh
python3 -m compileall -q deploy/spark/dashboard deploy/spark/container deploy/spark/prime deploy/spark/vllm-qwen38 deploy/spark/vllm-qwen4 deploy/spark/tensorfold-qwen4
python3 -c 'from cryptography.hazmat.primitives.ciphers.aead import AESGCM'
test_lock=$(mktemp)
trap 'rm -f "$test_lock"' EXIT
export PRIME_MAINTENANCE_LOCK="$test_lock"
export PYTHONPATH="$root/deploy/spark/dashboard:$root/deploy/spark/container${PYTHONPATH:+:$PYTHONPATH}"
python3 -m unittest discover -s deploy/spark/dashboard -p 'test*.py'
python3 -m unittest discover -s deploy/spark/prime -p 'test_*skill*.py'
python3 -m unittest discover -s evals/spark -p 'test_*.py'

if command -v node >/dev/null; then
  node --check deploy/spark/dashboard/app-v2.js
  node --check deploy/spark/dashboard/credentials.js
  node --check deploy/spark/dashboard/console-viewer.js
  node --check deploy/spark/dashboard/task-timer.js
  node --check deploy/spark/dashboard/timeout-controls.js
else
  echo "Note: Node.js unavailable; JavaScript syntax check skipped." >&2
fi

grep -Fq 'docs/prime-webui-sample.jpg' README.md
grep -Fq 'v0.5.47' README.md
grep -Fq 'does **not** authenticate with PAM' README.md
grep -Fq 'prime-web-password' README.md
echo "Release validation passed."
