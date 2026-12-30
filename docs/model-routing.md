# Adaptive effort and protected external inference

## Default behavior

Qwen4 35B A3B FP8 (`spark-qwen/qwen4-fp8`) remains the local default.
Nemotron is disabled but retained for rollback; it must not implement nontrivial
code. Approved external models may implement code as well as plan or review it.
Profiles govern tool permissions, not a mandatory reasoning level.

**Auto · agent chooses** starts the parent at low effort for assessment in every
profile. It no longer matches coding/finance/CAD/BMC keywords to high effort.
The agent may complete routine work directly, or delegate a bounded subtask at
a selected effort/model:

```python
await rlm.spawn(
    "Implement the bounded change, run its tests, and return evidence.",
    name="implementation-1",
    model="spark-qwen/qwen4-fp8",
    thinking="medium",
)
```

Call this Python API inside IPython. Routine coding can stay at Low. Use
Medium for unresolved uncertainty and High for repeated failed checks or
consequential review. A child uses its selected effort while the parent keeps
its original setting. Avoid recursive routing.

| Prime setting | Qwen4 request |
|---|---|
| Auto, Minimal or Low | low initially |
| Medium | high |
| High, extra-high or max | xhigh |
| Off | The SDK sends none and the task gateway disables thinking |

The local task gateway maps the old Qwen 3.8 selector to Qwen4 for previous
clients. Saved custom rules are normalized when read. The direct TensorFold endpoint
serves only `qwen4-fp8`. Existing history retains the original model names.

Explicit chat/project effort choices persist and override Auto; the injected
policy instructs local children to preserve that explicit choice. An external
model must receive a supported effort. Existing saved manual high settings are
not silently reset: choose Auto in the conversation header to adopt selection.

Effort does not increase decode throughput or guarantee correctness. All local
efforts use one resident model and a 262,144-token slot. The deployed
[TensorFold profile](../deploy/spark/tensorfold-qwen4/README.md) uses Qwen4
FP8 source weights, FP8 KV and a DFlash2 drafter. Qwen 3.8 and Nemotron
stay stopped. Cloud approvals remain separate from local effort.
Input and output share that context. The task deadline is a separate control.

## Reusing tool results

When you ask Prime to use a completed lookup, you can refer to the item
indirectly if a single record clearly fits. Name the target when several
items could match. Prime should ask for clarification if a target conflicts
with the recorded result.

On local Qwen requests with automatic tool selection, the gateway matches
the latest group of replies to function calls by ID, including parallel
calls that finish out of order. It adds a short reminder to use the recorded
values and preserve their types. The reminder contains no tool data.
It requires a complete exchange in this turn, unique IDs, small JSON objects
(up to 16,384 characters each) and agreement on fields shared by the
arguments and result. Parallel replies receive separate guidance to
select only the requested record when a user asks about a single item.
Failure flags prompt Qwen to check for a blocker and respect access denials.
Partial or ambiguous pairings and custom schemas receive no reminder.

For an explicit instruction to rely only on prior results, the gateway
removes tool definitions from the final generation and checks the whole
reply before forwarding it, including streaming responses. This also
applies to simple JSON readbacks of paired lookups. For one explicit
alphanumeric target and an agreed identifier field, unrelated result bodies
are withheld. The model still evaluates the evidence. It can ask for
clarification or describe a blocker. Normal follow-up actions can still use
tools under existing permission checks.

This recognizes common English instructions. It cannot replace permissions
or a separate policy for private data. With the TensorFold override enabled,
the gateway assigns a different prompt cache partition per authenticated
owner. Client-supplied cache salts cannot select another owner's partition.
Keep local-only conversations on the local route. No external approvals
are created by the engine switch.

## Structured results in OpenShell chats

To request a JSON object, start a new message with a directive on its own
line. Give the task on the following line.

```text
@json dimensions_mm,printable,failed_checks
Review the bracket dimensions and flag any failed print checks.
```

Prime also recognizes a standalone first line such as
`Return JSON with keys: dimensions_mm, printable, failed_checks` followed by
a task. The field list applies to this turn only. Use 1–16 distinct
names starting with an ASCII letter, up to 40 letters, digits or underscores.
Validate the keys, types and values before consuming any model output.
The agent can report a blocker instead of returning an object.

The local gateway checks bounded single-answer JSON attempts for exact keys,
duplicates and non-finite numbers. On a format error it requests at most one
correction with no tools. Matched Auto echoes also require identical typed
values. Tool calls, incomplete streams and plain-text blockers do not trigger
a retry. The gateway buffers contract replies up to 4 MiB. Larger first
responses pass through without repair. Ordinary replies stream normally.
This check cannot establish factual correctness or replace adapter validation.

For a simple result that should be repeated unchanged, use a separate request.

```text
@echo-json batch,count
Use IPython to read the last JSON line of /project/batches.txt and print it once.
```

With Auto, the local Qwen gateway can turn off thinking and further tool
selection for the final generation after one matching IPython result. It checks
the call ID, requested fields and a single small JSON object of integers,
booleans or short identifiers. Ambiguous output, retries, additional tool
calls, manual effort or an incompatible request leave inference unchanged.
The model still generates the reply. This is neither a byte-for-byte guarantee
nor a filter for sensitive data. Use it only for safe, non-sensitive data.
Keep approvals, access checks and decisions outside the echo step.
No change to external routing, tool grants or cloud consent is implied.

When preparing public copy, Prime is instructed to use verified facts and
avoid inferring product properties from a code. For ambiguous send or publish
requests it should clarify the specific item and destination. These are
model instructions. Action permissions and review stay with the tools.

## Initial model routing

1. A coding task using the legacy Nemotron default is redirected to Qwen unless
   an explicit model request is present. Nemotron never wins a code route.
2. The first explicit slash directive selects its enabled target. Code requests
   no longer override /codex or a capable selected external default.
3. Existing enabled phrase rules apply in priority order. Legacy
   nemotron-default rules only apply when that model is selected.
4. Otherwise the selected default handles the task, then chooses bounded
   delegations as appropriate.

Enabled/configured is NOT synonymous with privacy-approved. Any external route
must pass the protected gateway even if a directive or phrase rule selected it.
A denied external request returns an actionable JSON error, not a silent transfer
to another provider. Nemotron's code restriction survives custom phrase rules.
Normal disabled-rule target fallback behavior remains visible.

## Agent-selected external delegation

Inside OpenShell the agent reads:

```python
import json, urllib.request
routes = json.load(urllib.request.urlopen(
    "http://127.0.0.1:31000/routing-models", timeout=10
))
```

Only exact IDs in `externalModels` are available for external delegation. The
agent chooses one when difficult implementation, architecture, capability limits
or an independent critique justify cloud latency/cost, and passes it as the
`model` argument to `rlm.spawn`. Supply the smallest relevant task packet,
exclude credentials/unrelated history, state a short model/effort/reason update,
and verify the actual result. No hidden reasoning should be displayed.

The implemented adapter is **openai-codex via ChatGPT OAuth**, not the OpenAI
API-key route. Additional configured providers are not automatically supported
in OpenShell: they require a reviewed gateway adapter and separate approval.
Do not invent IDs or bypass the gateway with direct URLs or copied credentials.

## Protected no-training approval

The root-managed `/etc/prime-agent/inference-policy.json` lists exact models per
owner, bound to a SHA256 fingerprint of the installed Codex account ID. Approval
requires an explicit no-training attestation, non-secret review evidence and an
expiry. The gateway checks file ownership/permissions, account identity, model
and expiry on each new cloud request, including after credential refresh.
Missing/malformed/unsafe/expired approvals fail closed. A credential alone does
not grant approval. Local inference is unaffected.

After independently verifying the account/workspace and applicable no-training
controls, an administrator may run:

```bash
sudo /usr/local/libexec/prime-approve-inference-route \
  --owner USERNAME --model gpt-5.6-sol \
  --review-days 30 --confirm-no-training \
  --evidence "Describe the actual account policy/settings review; no secrets"
```

Repeat --model only for exact supported models intended for delegation. This
command records an administrator's attestation; it does not inspect provider
settings, verify legal compliance or create a no-training guarantee. Do not run
it merely because login works. Account changes invalidate the previous approval.
Review periods are 1-90 days. Revoke with:

```bash
sudo /usr/local/libexec/prime-approve-inference-route --owner USERNAME --revoke
```

Policy changes are read on new requests without restarting the gateway. They
do not retract already-sent requests or cancel an existing stream. Previous
approval files are retained root-only for recovery. No provider credentials are
printed, copied to the policy or exposed in the catalog.

**Limits:** no-training is not zero retention. This gate covers model requests
through the protected OpenShell model socket; it is not general network DLP,
perfect redaction, or enforcement of a provider's promises. Browser/search/upload
destinations and native host sessions need their own controls. Auxiliary cloud
model calls through this socket have the same checks. Task tools do not gain
authority to publish, trade, reboot, widen networking or approve providers.

## Installation and validation

The OpenShell installer installs inference_policy.py and the administrator
approval helper alongside the model gateway, but never creates approval or
overwrites an existing policy. Install the updated gateway and dashboard
together while agent tasks are idle; restart those services after the files are
installed. Qwen does not require a restart or a model/image rebuild.

Managed workspace instructions and both public policy templates must match.
Do not overwrite unrelated project instructions. Existing chat/project manual
settings and custom phrase rules are preserved.

Run `bash scripts/validate-release.sh` for routing, UI syntax, gateway HTTP and
policy regressions. Run `validate-qwen-effort.mjs` in the deployed runtime image
to verify low/medium/high/off wire values without external inference. Run
`validate-qwen-task.py` only while production tasks are idle for a real
OpenShell smoke test. It uses synthetic prompts and no external account.
