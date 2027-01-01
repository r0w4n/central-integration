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

The owner-dispatched `issue-implementer-live.yml` handles only [issue #166](https://github.com/r0w4n/central-integration/issues/166). After the protected bootstrap merges, reserve an isolated window using the same five Central workflow fences as the deterministic trial. Keep the base pinned and all merge gates active.

The assigned OpenCode Go model is `glm-5.3-flash`, distinct from the pinned reviewer. The gateway checks the public model identity, endpoint, limits and pricing. It reserves six named request slots at USD 0.22 each in an authenticated issue journal before sending any inference. An interrupted run retains the whole allotment across runner loss. There is at most one allotment each for `implement`, `review` and `ci` (USD 3.96 total worst-case liability); GitHub reruns cannot replenish the allowance. The container sees only the local gateway, and the separate publisher job receives neither the Go key nor executable candidate code.

1. Dispatch `implement` once. Confirm one App draft and attributable CI on its exact head. An actual test failure can authorize `ci`; a cancelled, infrastructure, unrelated or stale result does not. `ready` requires both actual test steps to pass.
2. On the ready PR, dispatch `review` only for an exact-head blocking check and App-authored review; dispatch `ci` only for attributable failed test steps. A new accepted candidate advances the same PR without rewriting history. A clean initial delivery is useful evidence but does not prove either remediation path in the absence of a real failure.
3. Inspect the final head. The owner posts `Fixture complete for <head-sha>.` on #166 as a new, unedited comment. Dispatch `complete` to attach `Closes #166` to the verified head. The owner releases the separately held policy by adding `canary-finish-check` to the PR only after current independent review and CI. Let GitHub merge; verify the exact downstream receipt and issue state before restoring Central workflows.
