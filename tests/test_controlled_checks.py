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
        self.assertRegex(trigger.group(1), r"pull_request:\s*\n")
        # pull_request.branches filters the BASE branch: Central PRs target
        # main, so a branch filter would disable the checks for Central PRs.
        self.assertNotRegex(trigger.group(1), r"pull_request:[\s\S]*?\bbranches:")
        condition = re.search(rf"^  {job}:\n(.*?)(?=^    steps:)", body, re.S | re.M)
        self.assertIsNotNone(condition)
        self.assertIn("github.event.pull_request.user.login == 'central-ai-publisher[bot]'",
                      condition.group(1))
        self.assertIn("contains(github.event.pull_request.body, '<!-- central-ai-generated-pr -->')",
                      condition.group(1))
        self.assertIn("startsWith(github.head_ref, 'ai/issue-')", condition.group(1))
        self.assertIn("github.event_name == 'pull_request'", condition.group(1))
        self.assertIn("github.event_name == 'workflow_dispatch'", condition.group(1))
        self.assertIn("github.ref == 'refs/heads/main'", condition.group(1))

    def test_controlled_pending_check_ignores_manual_prs(self):
        self.assert_owned_scope("controlled-pending-check.yml", "hold")

    def test_controlled_policy_check_ignores_manual_prs(self):
        self.assert_owned_scope("controlled-policy-check.yml", "policy")

    def test_manual_pr_head_branch_is_excluded(self):
        self.assertFalse("canary/peer-review-clean-test".startswith("ai/issue-"))
        self.assertTrue("ai/issue-123".startswith("ai/issue-"))


if __name__ == "__main__":
    unittest.main()
