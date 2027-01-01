"""Trusted, one-generation hosted fixture. Never runs candidate code."""

import base64
import hashlib
import json
import os
import re
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


REPO = "r0w4n/central-integration"
REPO_ID = 1494892374
OWNER = 6553343
ISSUE = 161
ISSUE_ID = 7433284332
CONTRACT = "aa4310246efc73c94f29c7ced516341520a90a029b26492a374904aa20a6af39"
BRANCH = "implementer-canary/issue-161-g1"
TITLE = "Add integer parity helper"
APP_SLUG = "r0w4n-issue-implementer"
JOURNAL_ACTOR = 41898282  # github-actions[bot]
MARKER = "<!-- issue-implementer-fixture:v1 "
CANARY = ".github/workflows/issue-implementer-canary.yml"
CENTRAL = (
    "opencode-ai-task.yml",
    "ai-review-reconciliation.yml",
    "adversarial-review.yml",
    "ai-ci-remediation.yml",
    "ai-branch-sync.yml",
)
OPERATIONS = {
    "claim": "publish",
    "branch-intent": "publish",
    "create-intent": "publish",
    "recover": "recover",
    "pause": "pause",
    "recovered-cancellation": "recover",
    "body-intent": "ready",
    "ready-intent": "ready",
}
SHA = re.compile(r"[0-9a-f]{40}")


class Refused(Exception):
    pass


def require(value, reason):
    if not value:
        raise Refused(reason)


class GitHub:
    def __init__(self, token):
        require(token, "Required GitHub credential is missing.")
        self.token = token

    def request(self, path, method="GET", data=None, *, missing=False):
        url = f"https://api.github.com{path}"
        body = json.dumps(data).encode() if data is not None else None
        request = Request(
            url, data=body, method=method, headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {self.token}",
                "Content-Type": "application/json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )
        try:
            with urlopen(request, timeout=15) as reply:
                raw = reply.read(2_000_001)
                require(len(raw) <= 2_000_000, "GitHub response exceeds fixture limit.")
                return json.loads(raw) if raw else None
        except HTTPError as error:
            if missing and error.code == 404:
                return None
            raise Refused(f"GitHub {method} failed (HTTP {error.code}); reconcile before retry.") from None
        except (URLError, TimeoutError):
            raise Refused(f"GitHub {method} did not confirm an outcome; reconcile before retry.") from None

    def repo(self, path, method="GET", data=None, **options):
        return self.request(f"/repos/{REPO}/{path}", method, data, **options)


def candidate_files(source, tests):
    require("def is_even(" not in source and "def test_is_even(" not in tests,
            "The fixed candidate is already present or its name conflicts.")
    seam = '\n\nif __name__ == "__main__":'
    require(tests.count(seam) == 1, "The fixture test insertion point moved.")
    function = (
        '\n\ndef is_even(value):\n'
        '    """Return whether an integer is even."""\n'
        '    return value % 2 == 0\n'
    )
    test = (
        '\n    def test_is_even(self):\n'
        '        for value, expected in ((-4, True), (-3, False), (0, True), (7, False), (8, True)):\n'
        '            with self.subTest(value=value):\n'
        '                self.assertIs(app.is_even(value), expected)\n'
    )
    return {"app.py": source + function, "tests/test_app.py": tests.replace(seam, test + seam)}


class Fixture:
    def __init__(self, reader, base, run, operation):
        self.reader = reader
        self.base = base
        self.run = run
        self.operation = operation
        self.publisher = None
        self.records = {}
        self.comments = []

    def authority(self):
        require(self.reader.repo("git/ref/heads/main")["object"]["sha"] == self.base,
                "The trusted default-branch commit changed.")
        issue = self.reader.repo(f"issues/{ISSUE}")
        frozen = f'{issue["title"]}\n{issue["body"]}\n'.encode()
        require(
            issue["id"] == ISSUE_ID and issue["state"] == "open"
            and issue["user"]["id"] == OWNER and issue["user"]["type"] == "User"
            and "pull_request" not in issue and issue["labels"] == []
            and hashlib.sha256(frozen).hexdigest() == CONTRACT,
            "Fixture grant is no longer current.",
        )
        rules = self.reader.repo("rules/branches/main")
        required_checks = {
            (check["context"], check.get("integration_id"))
            for rule in rules if rule["type"] == "required_status_checks"
            for check in rule["parameters"]["required_status_checks"]
        }
        require(("peer-review", 6479356) in required_checks
                and ("central-ai/ai-policy", None) in required_checks
                and ("Integration tests", 15368) in required_checks
                and ("Secondary integration tests", 15368) in required_checks,
                "Required fixture merge gates changed.")
        self.check_isolation()

    def check_isolation(self):
        for name in CENTRAL:
            workflow = self.reader.repo(f"actions/workflows/{name}")
            require(workflow["state"] == "disabled_manually",
                    f"Central writer has not been paused: {name}.")
            for status in ("in_progress", "queued", "waiting", "pending", "requested"):
                runs = self.reader.repo(f"actions/workflows/{workflow['id']}/runs?status={status}&per_page=1")
                require(not runs["workflow_runs"], f"Central writer has not drained: {name}.")

    def check_run(self, number, operation):
        run = self.reader.repo(f"actions/runs/{number}")
        require(
            run["repository"]["id"] == REPO_ID and run["head_sha"] == self.base
            and run["head_branch"] == "main" and run["path"] == CANARY
            and run["event"] == "workflow_dispatch" and run["run_attempt"] == 1
            and run["actor"]["id"] == OWNER and run["triggering_actor"]["id"] == OWNER
            and run["display_title"] == f"Implementer fixture: {operation} #{ISSUE}",
            "Fixture workflow or run provenance could not be confirmed.",
        )
        return run

    def preflight(self):
        require(SHA.fullmatch(self.base) and self.operation in OPERATIONS.values(),
                "Invalid fixture dispatch.")
        self.check_run(self.run, self.operation)
        self.authority()

    def load_records(self):
        self.comments = self.reader.repo(f"issues/{ISSUE}/comments?per_page=100")
        require(len(self.comments) < 100, "Fixture journal exceeds its bounded read.")
        self.records = {}
        verified_runs = set()
        for comment in self.comments:
            if comment["user"]["id"] != JOURNAL_ACTOR or not comment["body"].startswith(MARKER):
                continue
            require(comment["created_at"] == comment["updated_at"], "Fixture journal was edited.")
            match = re.fullmatch(
                re.escape(MARKER) + r"([a-z-]+) ([0-9]+) ([0-9a-f]{40}) ([0-9a-f]{40}) -->",
                comment["body"],
            )
            require(match, "Invalid fixture journal entry.")
            name, run, base, head = match.groups()
            require(name in OPERATIONS and name not in self.records and base == self.base,
                    "Conflicting fixture journal entry.")
            if (run, OPERATIONS[name]) not in verified_runs:
                self.check_run(run, OPERATIONS[name])
                verified_runs.add((run, OPERATIONS[name]))
            self.records[name] = (run, head)

    def record(self, name, head):
        require(name not in self.records and OPERATIONS[name] == self.operation,
                "Fixture operation has already been recorded.")
        body = f"{MARKER}{name} {self.run} {self.base} {head} -->"
        created = self.reader.repo(f"issues/{ISSUE}/comments", "POST", {"body": body})
        saved = self.reader.repo(f"issues/comments/{created['id']}")
        require(saved["body"] == body and saved["user"]["id"] == JOURNAL_ACTOR
                and saved["created_at"] == saved["updated_at"],
                "Could not confirm durable fixture journal entry.")
        self.records[name] = (str(self.run), head)

    def candidate(self):
        commit = self.reader.repo(f"git/commits/{self.base}")
        tree = commit["tree"]["sha"]
        listing = self.reader.repo(f"git/trees/{tree}?recursive=1")
        require(not listing["truncated"], "Incomplete fixture source tree.")
        entries = {entry["path"]: entry for entry in listing["tree"]}
        contents = {}
        for path in ("app.py", "tests/test_app.py"):
            entry = entries[path]
            require(entry["type"] == "blob" and entry["mode"] == "100644",
                    "Unexpected fixture source mode.")
            row = self.reader.repo(f"git/blobs/{entry['sha']}")
            require(row["encoding"] == "base64"
                    and row["size"] < 30_000, "Unexpected fixture source file.")
            contents[path] = base64.b64decode(row["content"]).decode("utf-8")
        changes = [
            {"path": path, "mode": "100644", "type": "blob", "content": content}
            for path, content in candidate_files(contents["app.py"], contents["tests/test_app.py"]).items()
        ]
        updated = self.publisher.repo("git/trees", "POST", {"base_tree": tree, "tree": changes})
        result = self.publisher.repo("git/commits", "POST", {
            "message": TITLE, "tree": updated["sha"], "parents": [self.base],
        })
        require(SHA.fullmatch(result["sha"]), "GitHub did not return a candidate commit.")
        return result["sha"]

    def live_ref(self):
        row = self.reader.repo(f"git/ref/heads/{BRANCH}", missing=True)
        return row["object"]["sha"] if row is not None else None

    def pull_requests(self):
        query = urlencode({"head": f"r0w4n:{BRANCH}", "state": "all", "per_page": 100})
        return self.reader.repo(f"pulls?{query}")

    def body(self, head, *, complete=False):
        link = f"Closes #{ISSUE}" if complete else f"References #{ISSUE}"
        checks = ("Both integration workflows executed their unit test steps on this candidate. "
                  "Independent review and native merge are not yet verified."
                  if complete else "Hosted CI and independent review are not yet verified.")
        return (
            f"Fixture generation 1, candidate `{head}`.\n\n"
            "Acceptance: `is_even` returns integer parity; tests cover both signs and zero. "
            "Only `app.py` and `tests/test_app.py` change.\n\n"
            f"{checks}\n\n{link}"
        )

    def publish(self):
        require("create-intent" not in self.records,
                "PR create was attempted. Use recover; never repeat create.")
        require(not self.pull_requests(), "An existing PR must be reconciled first.")
        if "claim" not in self.records:
            require(self.live_ref() is None, "Unowned fixture branch already exists.")
            self.record("claim", self.base)
        if "branch-intent" not in self.records:
            require(self.live_ref() is None, "Unowned fixture branch already exists.")
            head = self.candidate()
            self.record("branch-intent", head)
            self.authority()
            self.publisher.repo("git/refs", "POST", {"ref": f"refs/heads/{BRANCH}", "sha": head})
        head = self.records["branch-intent"][1]
        require(self.live_ref() == head, "Fixture branch outcome is uncertain or divergent.")
        self.authority()
        require(not self.pull_requests(), "A fixture PR appeared during publication.")
        self.record("create-intent", head)
        self.authority()
        self.publisher.repo("pulls", "POST", {
            "title": TITLE, "head": BRANCH, "base": "main", "draft": True,
            "body": self.body(head),
        })
        raise Refused("Injected lost PR-create acknowledgement after the remote call; use recover.")

    def observe(self):
        require("branch-intent" in self.records and "create-intent" in self.records,
                "No durable PR-create intent to reconcile.")
        head = self.records["create-intent"][1]
        require(head == self.records["branch-intent"][1] == self.live_ref(),
                "The fixture branch does not match publication intent.")
        pulls = self.pull_requests()
        require(len(pulls) == 1, "PR outcome uncertain or ambiguous; no second create.")
        pull = self.reader.repo(f"pulls/{pulls[0]['number']}")
        bot = self.reader.request(f"/users/{APP_SLUG}%5Bbot%5D")
        require(
            pull["state"] == "open" and pull["user"]["id"] == bot["id"]
            and pull["title"] == TITLE
            and pull["head"]["repo"]["id"] == REPO_ID and pull["head"]["ref"] == BRANCH
            and pull["head"]["sha"] == head and pull["base"]["repo"]["id"] == REPO_ID
            and pull["base"]["ref"] == "main" and pull["base"]["sha"] == self.base,
            "The observed PR does not match the authorised fixture.",
        )
        print(f"Observed fixture PR #{pull['number']} on {head}; draft={pull['draft']}", flush=True)
        return pull, head

    def recover(self):
        _, head = self.observe()
        if "recover" not in self.records:
            self.record("recover", head)
        if "pause" in self.records and "recovered-cancellation" not in self.records:
            run, paused_head = self.records["pause"]
            require(paused_head == head and self.check_run(run, "pause")["conclusion"] == "cancelled",
                    "The pause run was not cancelled at this head.")
            self.record("recovered-cancellation", head)

    def pause(self):
        pull, head = self.observe()
        require(pull["draft"] and "recover" in self.records, "Recover the fixture draft before cancellation.")
        self.record("pause", head)
        print("Durable pause recorded; cancel this run now.", flush=True)
        time.sleep(180)
        raise Refused("Cancellation was not observed during the bounded fixture pause.")

    def attest_and_check(self, pull, head):
        run, paused_head = self.records.get("pause", ("", ""))
        require(paused_head == head and self.records.get("recovered-cancellation", ("", ""))[1] == head
                and self.check_run(run, "pause")["conclusion"] == "cancelled",
                "The fixture has no confirmed cancelled run for this head.")
        attestations = [comment for comment in self.comments
                        if comment["user"]["id"] == OWNER
                        and comment["created_at"] == comment["updated_at"]
                        and comment["body"] == f"Fixture complete for {head}."]
        require(len(attestations) == 1, "Independent current-head completion attestation is missing or ambiguous.")
        number = pull["number"]
        timeline = self.reader.repo(f"issues/{number}/timeline?per_page=100")
        require(len(timeline) < 100 and not any(
            item["event"] in ("closed", "reopened", "convert_to_draft",
                              "converted_to_draft", "ready_for_review")
            for item in timeline
        ), "Draft ownership is ambiguous or changed.")
        require(not any(label["name"] == "canary-finish-check" for label in pull["labels"]),
                "The owner policy hold must be in place before ready.")
        statuses = self.reader.repo(f"commits/{head}/statuses?per_page=100")
        policy = next((status for status in statuses if status["context"] == "central-ai/ai-policy"), None)
        require(policy and policy["state"] == "pending" and policy["description"] == "canary policy pending"
                and policy["creator"]["id"] == JOURNAL_ACTOR,
                "The required policy context does not confirm the fixture merge hold.")
        for workflow, job_name in (
            ("quality.yml", "Integration tests"),
            ("secondary-quality.yml", "Secondary integration tests"),
        ):
            query = urlencode({"head_sha": head, "event": "pull_request", "per_page": 10})
            runs = self.reader.repo(f"actions/workflows/{workflow}/runs?{query}")["workflow_runs"]
            require(runs and len(runs) < 10, "Current fixture CI evidence is missing or ambiguous.")
            ci = max(runs, key=lambda row: row["run_number"])
            require(ci["event"] == "pull_request" and ci["head_sha"] == head
                    and ci["head_repository"]["id"] == REPO_ID and ci["head_branch"] == BRANCH
                    and ci["conclusion"] == "success", "Required fixture CI has not passed.")
            jobs = self.reader.repo(f"actions/runs/{ci['id']}/attempts/{ci['run_attempt']}/jobs")["jobs"]
            require(any(
                f"eligibility evidence v1 pr={number} base={self.base} event=" in job["name"]
                and job["conclusion"] == "success" for job in jobs
            ), "CI is not attributable to this PR and base.")
            require(any(
                job["name"] == job_name and job["conclusion"] == "success"
                and any(step["name"] == "Run python -m unittest discover -s tests -v"
                        and step["conclusion"] == "success" for step in job["steps"])
                for job in jobs
            ), "A green check without the actual test step is not validation.")
            print(f"Verified {job_name}: run {ci['id']} attempt {ci['run_attempt']}.", flush=True)

    def ready(self):
        pull, head = self.observe()
        require(pull["draft"] and "ready-intent" not in self.records,
                "Ready outcome is already recorded or the PR changed; use recover.")
        body = self.body(head, complete=True)
        number = pull["number"]
        if "body-intent" in self.records:
            require(self.records["body-intent"][1] == head and pull["body"] == body,
                    "PR body outcome is uncertain; no repeat edit.")
        else:
            require(pull["body"] == self.body(head), "The draft description changed.")
            self.attest_and_check(pull, head)
            self.record("body-intent", head)
            self.authority()
            self.publisher.repo(f"pulls/{number}", "PATCH", {"body": body})
        current, _ = self.observe()
        require(current["draft"] and current["body"] == body, "Could not confirm the updated draft.")
        self.attest_and_check(current, head)
        self.record("ready-intent", head)
        self.authority()
        current, _ = self.observe()
        require(current["draft"] and current["body"] == body,
                "The PR changed between ready intent and promotion.")
        result = self.publisher.request("/graphql", "POST", {
            "query": "mutation($id:ID!){markPullRequestReadyForReview(input:{pullRequestId:$id})"
                     "{pullRequest{isDraft headRefOid}}}",
            "variables": {"id": pull["node_id"]},
        })
        require(not result.get("errors"), "GitHub did not confirm ready promotion.")
        confirmed, _ = self.observe()
        require(not confirmed["draft"] and confirmed["body"] == body,
                "Could not confirm the ready fixture at the expected head.")

    def execute(self):
        self.load_records()
        if self.operation in ("publish", "ready"):
            require(os.getenv("PUBLISHER_SLUG") == APP_SLUG
                    and os.getenv("PUBLISHER_APP_ID") not in (None, "", "15368", "6479356"),
                    "Dedicated issue implementer App is not configured.")
            self.publisher = GitHub(os.environ["PUBLISHER_TOKEN"])
        operations = {"publish": self.publish, "recover": self.recover,
                      "pause": self.pause, "ready": self.ready}
        operations[self.operation]()


if __name__ == "__main__":
    try:
        fixture = Fixture(GitHub(os.environ["JOURNAL_TOKEN"]), os.environ["GITHUB_SHA"],
                          os.environ["GITHUB_RUN_ID"], os.environ["OPERATION"])
        fixture.preflight()
        if sys.argv[1] == "execute":
            fixture.execute()
    except Refused as error:
        print(f"::error::{error}", flush=True)
        sys.exit(1)
    except (KeyError, TypeError, ValueError, OSError):
        print("::error::Invalid or unreadable fixture state. No blind retry.", flush=True)
        sys.exit(1)
