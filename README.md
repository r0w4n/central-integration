# Central integration consumer

Private, disposable hosted integration environment for Central AI Workflow. Never deploy from this repository. No production data or application credentials belong here.

## Candidate under test
Central main, `684bc872ccf886a4c2f7da568a4a5bcd6ad828c7`. All cross-repository reusable workflow calls pin this immutable SHA. Candidate updates must use a reviewed fixture PR and a consistent new pin. The previous pin was the PR #155 head commit; after the squash merge and branch deletion GitHub could no longer resolve its reusable workflow files, so every actual call failed at startup even though the commit object remained readable through the API.

Two independent validation workflows require **Integration tests** and **Secondary integration tests**; both pass the identical complete required-check list to Central. Python tests are intentionally tiny. Normal event-driven implementation, review, reconciliation, CI remediation and branch sync callers are installed; scheduled sweeps are omitted to avoid idle runner use, with manual dispatch available to exercise the fallback. Automatic merging remains disabled in both repository settings and bounded-review input until explicitly authorised for an isolated merge trial.

## Owner setup (before creating test issues)
- Central App installation must include this repository.
- Repository Actions secrets: APP_ID, APP_PRIVATE_KEY, OPENCODE_GO_API_KEY, PEER_REVIEW_APP_ID, PEER_REVIEW_APP_PRIVATE_KEY, ISSUE_PLANNER_APP_ID, ISSUE_PLANNER_APP_PRIVATE_KEY. OPENAI_API_KEY is optional only if an authorised test uses Codex. Never print credential values.
- Ensure Central permits this private repository to call its reusable workflows.
- Protect main: require a pull request; require both named checks and strict up-to-date branches; block force pushes and deletion; do not allow the App to bypass checks. Bootstrap PR must land before required checks are selected if they are not yet available.
- Do not select the dynamic eligibility evidence job itself as required.

## Trials
Use the candidate's [hosted runbook](https://github.com/r0w4n/central-ai-workflow/blob/684bc872ccf886a4c2f7da568a4a5bcd6ad828c7/examples/integration-consumer/README.md). Start with one deliberately small issue affecting only app.py and tests/test_app.py. Apply the `ai-task` label as the repository owner; no manual Todo transition is required. Central records progress automatically. Owner dispatch recovery remains subject to Central's existing active-task checks; observe actual App draft creation, synchronize CI, independent review and ready promotion. Inspect full check-run names and suite IDs and actual test-step conclusions, not only green workflows. Preserve exact head/base and record links. Newly authorised issues are also used to verify event-driven task pickup: applying the label is the trigger under test, so the workflow is never dispatched manually for that check. For #61 use separate scratch PRs and a controlled target-branch change via a reviewed PR. Do not stage conflicts in Rudiment.

This bootstrap does not establish hosted acceptance or configure native protection. Do not start an AI trial until the owner confirms protection and credential setup.

Peer-review generic endpoint canary: 2027-01-02.
