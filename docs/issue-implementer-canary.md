# Hosted issue-implementer trial

Milestones 1–2 of [issue-implementer #1](https://github.com/r0w4n/issue-implementer/issues/1). One fixed candidate for [#161](https://github.com/r0w4n/central-integration/issues/161). The publisher contains no implementation model, generic inputs, candidate code execution or ability to arm or merge a PR. The existing independent reviewer is unchanged.

## Owner setup

1. Merge the protected bootstrap after its independent review and required checks. Leave `main` rules in force.
2. Install the dedicated `r0w4n-issue-implementer` App on **only** this fixture, with Contents and Pull requests read/write and mandatory Metadata read. No workflow permission or ruleset bypass. Set the repository Actions secrets `ISSUE_IMPLEMENTER_APP_ID` (the numeric App ID) and `ISSUE_IMPLEMENTER_APP_PRIVATE_KEY`. The workflow has no credential fallback. Confirm the App is distinct from the Central and peer-review Apps using its numeric ID, and verify the live ruleset bypass list. The fixture will also require the live reviewer, policy and both CI check contexts.
3. Reserve an isolated window. Pause `opencode-ai-task.yml`, `ai-review-reconciliation.yml`, `adversarial-review.yml`, `ai-ci-remediation.yml` and `ai-branch-sync.yml`; let prior work drain. Leave both quality workflows, peer review, controlled policy and the merge receipt active. The publisher checks Central is disabled with no queued or active runs and fails closed otherwise. Keep #161 open, unchanged and unlabelled. Use fresh dispatches on `main` without unrelated changes to its tip during the trial.

## Evidence and dispatch order

Use `issue-implementer-canary.yml`, `main`, `issue_number=161`, with the operations below. Use fresh runs rather than GitHub's rerun button.

| Step | Observe |
| --- | --- |
| Wrong issue, then `publish` | Wrong issue fails before App mint. The authorised publish records a claim, creates the intended branch, journals PR-create intent, then intentionally reports a lost acknowledgement after GitHub accepts PR creation. Its visible failure is expected. A second `publish` refuses before another create. |
| `recover` | Confirm exactly one open App-authored draft at the journalled head/base. Record PR number, SHA and recovery run. |
| `pause` | Wait for “Durable pause recorded”; cancel this specific run. Confirm its native conclusion is `cancelled`. |
| `recover` | Recover the same draft and SHA, recording the cancelled run's recovery. The reference and PR are untouched. |
| `ready` | First wait for actual unit test steps in both hosted CI workflows. The owner inspects the exact candidate then adds one unedited comment on **#161**: `Fixture complete for <head-sha>.` The publisher checks the attestation, cancellation/recovery and exact CI evidence, attaches `Closes #161` and marks the same PR ready. |
| Hold and release | Observe the independent review on the same head and the native policy check holding merge. The owner alone may add `canary-finish-check` **to that PR**, after reconfirming the head, approval and hold intent; keep it off #161. The label-based fixture gate is a manual release, not a proof of unattended withdrawal safety. |
| Native result | Record app/PR, head/base, CI runs/actual test steps, review and workflow resolution, merge commit, downstream **Issue implementer merge receipt** push run on that commit, and #161's closed state. Assert one PR across all states with the fixed branch; verify no other issue closed from the PR. |

If a create or ready request is uncertain, reconcile; do not mint a new branch or start another generation for this fixture. If an unexpected protected change, review blocker, revoked grant, changed head, loss of Central isolation or unknown GitHub result occurs, withhold the policy label and have the owner hold/reconcile the PR. On completion or explicit handover, restore the paused Central callers and remove the disposable App credentials when no longer needed.

## Stage A: substrate feasibility

The `Issue implementer substrate feasibility` check runs OpenCode V2.7.0 against a fake OpenAI-compatible provider. The non-root Linux container has a read-only root, no external network or Git checkout, an isolated home, a disposable workspace, and one read-only mount containing the request gateway socket. The provider and its dummy credential stay outside the container. The fixture runs the actual edit and shell-test tool calls. Auxiliary title requests use the same metered route.

See `.github/implementer-stage-a/gateway.py` for the versioned fixture limits. Each request reserves worst-case synthetic spend in a persistent controller SQLite file before the upstream send. Only confirmed terminal usage settles it. The suite kills the gateway after the fake provider accepts a request, then shows a new gateway on that file cannot spend the reserved amount. Missing state, changed terms and duplicate settlement fail closed. This covers process/worker failure on retained controller storage, not loss of the storage itself.

The fake run ends at trusted capture and verifies only its fixed candidate; it makes no GitHub writes. It does not qualify a live provider's prices, maximum liability, stream semantics, or a production placement for persistent controller state. Before attempting the real-model canary, require a pinned eligible model and a provable live-provider bound, retain the ledger outside disposable workers, and connect trusted capture to the same fenced publisher used for the admitted delivery.

## Stage B: real-model trial

The owner-dispatched `issue-implementer-live.yml` handles only [issue #171](https://github.com/r0w4n/central-integration/issues/171), a fresh fixture grant with the same frozen Euclidean contract as #166. The earlier #166 generation stopped unverified and its journal stays untouched as evidence. After the protected bootstrap merges, reserve an isolated window using the same five Central workflow fences as the deterministic trial. Keep the base pinned and all merge gates active.

The controller verifies every public free catalogue before inference. Use these hardcoded rungs in order:

| Rung | Chat API base | Exact free model | Repository secret |
| --- | --- | --- | --- |
| [xKiro](https://docs.xkiro.com/api/list-models/) | `https://api.xkiro.com/v1` | `qwen/qwen3.8-max:free` | `XKIRO_API_KEY` |
| [OpenCode Console](https://opencode.ai/docs/console/api/inference/) | `https://opencode.ai/inference/openai/v1` | `deepseek-v4.1-flash-free` | `OPENCODE_GO_API_KEY` (existing vault name) |
| [OpenRouter](https://openrouter.ai/docs/guides/routing/model-variants/free) | `https://openrouter.ai/api/v1` | `prime-intellect/intellect-4:free` | `OPENROUTER_API_KEY` |

xKiro must report `billing: free` for this key. OpenCode's catalogue advertises the Console endpoint, not the Go route; its documented client-only restriction still applies. If reached, the trial probes it through the pinned OpenCode process and gateway **after** the owner merge and reservation, before assigning it to the actual slice. A provider 403 rotates without a paid request or an attempt to bypass the restriction. OpenRouter uses a zero-price request with fallback disabled and known paid add-ons disabled. Its key must also report a lifetime zero paid cap (including BYOK), because workspace-locked add-ons can override request settings. This is only checked if OpenRouter is reached.

The authenticated issue journal reserves six request slots at USD 0 before inference, shared by all rungs, tool continuations, auxiliary calls and the OpenCode probe. Each operation can reserve once (`implement`, `review`, `ci`), at most 18 slots across the generation. Cancellation or an unknown result cannot replenish capacity. Only a verified auth, quota, timeout, or upstream 5xx failure before any candidate changes can retire a rung and move to the next. It is journalled with the rung and consumed slot count. Unverified streams, price drift, invalid candidates and quality failures stop. Each agent process gets only its assigned model and metered socket; only the isolated gateway uses that rung's key. The publisher receives no provider credentials and executes no candidate code. Review is independent via direct `https://api.subq.ai/v1`, model `subq-savant-1.5`.

When a rung stops without a verified infrastructure failure, the sandbox emits one structured `SANDBOX_EVIDENCE` record with fixed categories and reason codes, exit status, bounded event counters and provider error types or status codes. It never includes messages, headers, credentials, prompts or candidate content. The controller validates and prints that record, then journals an `unverified-<rung>` entry that classifies the outcome as a local OpenCode failure, a gateway policy rejection, or an unverified upstream response or stream. Every unverified outcome remains fail-closed: it does not rotate the rung and does not publish. Journal entries stay bound to the base commit, so a stopped generation cannot be replayed; a new fixture grant requires a fresh generation and slot allocation.

1. Dispatch `implement` once. Confirm one App draft and attributable CI on its exact head. An actual test failure can authorize `ci`; a cancelled, infrastructure, unrelated or stale result does not. `ready` requires both actual test steps to pass.
2. On the ready PR, dispatch `review` only for an exact-head blocking check and App-authored review; dispatch `ci` only for attributable failed test steps. A new accepted candidate advances the same PR without rewriting history. A clean initial delivery is useful evidence but does not prove either remediation path in the absence of a real failure.
3. Inspect the final head. The owner posts `Fixture complete for <head-sha>.` on #171 as a new, unedited comment. Dispatch `complete` to attach `Closes #171` to the verified head. The owner releases the separately held policy by adding `canary-finish-check` to the PR only after current independent review and CI. Let GitHub merge; verify the exact downstream receipt and issue state before restoring Central workflows.
