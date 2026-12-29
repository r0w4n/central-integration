"""Controlled canary fixtures must only apply to Central-owned AI pull requests.

A manual PR must not start a controlled pending check or publish a controlled
policy status, so it gets no controlled-check failure and can merge normally.
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github/workflows"


def text(name):
    return (WORKFLOWS / name).read_text(encoding="utf-8")


class ControlledCheckOwnership(unittest.TestCase):
    def assert_owned_scope(self, name, job):
        body = text(name)
        trigger = re.search(r"^on:\n(.*?)^permissions:", body, re.S | re.M)
        self.assertIsNotNone(trigger)
        self.assertRegex(trigger.group(1), r"pull_request:\s*\n\s*branches:\s*\['ai/issue-\*'\]")
        condition = re.search(rf"^  {job}:\n(.*?)(?=^    steps:)", body, re.S | re.M)
        self.assertIsNotNone(condition)
        self.assertIn("github.event.pull_request.user.login == 'central-ai-publisher[bot]'",
                      condition.group(1))
        self.assertIn("contains(github.event.pull_request.body, '<!-- central-ai-generated-pr -->')",
                      condition.group(1))
        self.assertIn("github.event_name == 'workflow_dispatch'", condition.group(1))

    def test_controlled_pending_check_ignores_manual_prs(self):
        self.assert_owned_scope("controlled-pending-check.yml", "hold")

    def test_controlled_policy_check_ignores_manual_prs(self):
        self.assert_owned_scope("controlled-policy-check.yml", "policy")

    def test_manual_pr_branch_does_not_match_owned_branch_filter(self):
        # The trigger branch pattern only accepts Central ai/issue-<n> branches.
        for name in ("controlled-pending-check.yml", "controlled-policy-check.yml"):
            self.assertNotIn("branches: ['canary/", text(name))
        self.assertFalse(re.fullmatch(r"ai/issue-.*", "canary/peer-review-clean-test"))


if __name__ == "__main__":
    unittest.main()
