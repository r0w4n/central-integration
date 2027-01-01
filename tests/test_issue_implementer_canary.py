import importlib.util
from pathlib import Path
import unittest
from unittest.mock import Mock


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "fixture_publisher", ROOT / ".github/issue-implementer-canary.py"
)
canary = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(canary)
BASE = "a" * 40
HEAD = "b" * 40


class FixtureTests(unittest.TestCase):
    def test_fixed_candidate(self):
        source = (ROOT / "app.py").read_text()
        tests = (ROOT / "tests/test_app.py").read_text()
        # This regression also runs after the fixture PR is merged.
        if "def is_even(" in source:
            source = source[:source.index("\n\ndef is_even(")]
            start = tests.index("\n    def test_is_even(")
            end = tests.index('\n\nif __name__ == "__main__":', start)
            tests = tests[:start] + tests[end:]
        candidate = canary.candidate_files(source, tests)
        self.assertEqual(set(candidate), {"app.py", "tests/test_app.py"})
        for path, content in candidate.items():
            compile(content, path, "exec")
        self.assertIn("return value % 2 == 0", candidate["app.py"])
        with self.assertRaises(canary.Refused):
            canary.candidate_files(candidate["app.py"], tests)

    def test_an_active_central_writer_blocks_the_fixture(self):
        reader = Mock()
        reader.repo.return_value = {"state": "active"}
        fixture = canary.Fixture(reader, BASE, "10", "publish")
        with self.assertRaisesRegex(canary.Refused, "not been paused"):
            fixture.check_isolation()
        reader.repo.assert_called_once_with("actions/workflows/opencode-ai-task.yml")

    def test_lost_create_reply_and_duplicate_wake(self):
        fixture = canary.Fixture(Mock(), BASE, "10", "publish")
        fixture.records = {"claim": ("8", BASE), "branch-intent": ("8", HEAD)}
        fixture.publisher = Mock()
        fixture.authority = Mock()
        fixture.pull_requests = Mock(return_value=[])
        fixture.live_ref = Mock(return_value=HEAD)
        fixture.record = Mock(side_effect=lambda name, head: fixture.records.update({name: ("10", head)}))
        with self.assertRaisesRegex(canary.Refused, "lost PR-create acknowledgement"):
            fixture.publish()
        with self.assertRaisesRegex(canary.Refused, "never repeat create"):
            fixture.publish()
        fixture.publisher.repo.assert_called_once()
        self.assertEqual(fixture.publisher.repo.call_args.args[:2], ("pulls", "POST"))
        self.assertTrue(fixture.publisher.repo.call_args.args[2]["draft"])
        self.assertNotIn("Closes", fixture.publisher.repo.call_args.args[2]["body"])

    def test_no_visible_pr_is_uncertain_after_create(self):
        fixture = canary.Fixture(Mock(), BASE, "11", "recover")
        fixture.records = {"branch-intent": ("10", HEAD), "create-intent": ("10", HEAD)}
        fixture.live_ref = Mock(return_value=HEAD)
        fixture.pull_requests = Mock(return_value=[])
        fixture.record = Mock()
        with self.assertRaisesRegex(canary.Refused, "no second create"):
            fixture.recover()
        fixture.record.assert_not_called()

    def test_cancelled_pause_recovers_once_at_confirmed_head(self):
        fixture = canary.Fixture(Mock(), BASE, "13", "recover")
        fixture.records = {"recover": ("11", HEAD), "pause": ("12", HEAD)}
        fixture.observe = Mock(return_value=({"draft": True}, HEAD))
        fixture.record = Mock(side_effect=lambda name, head: fixture.records.update({name: ("13", head)}))
        fixture.check_run = Mock(return_value={"conclusion": "in_progress"})
        with self.assertRaisesRegex(canary.Refused, "not cancelled"):
            fixture.recover()
        fixture.record.assert_not_called()
        fixture.check_run.return_value = {"conclusion": "cancelled"}
        fixture.recover()
        fixture.recover()
        fixture.record.assert_called_once_with("recovered-cancellation", HEAD)

    def test_uncertain_body_or_ready_write_is_not_repeated(self):
        fixture = canary.Fixture(Mock(), BASE, "14", "ready")
        fixture.publisher = Mock()
        fixture.records = {"body-intent": ("13", HEAD)}
        pull = {"number": 123, "draft": True, "body": fixture.body(HEAD)}
        fixture.observe = Mock(return_value=(pull, HEAD))
        with self.assertRaisesRegex(canary.Refused, "no repeat edit"):
            fixture.ready()
        fixture.records["ready-intent"] = ("13", HEAD)
        with self.assertRaisesRegex(canary.Refused, "already recorded"):
            fixture.ready()
        self.assertEqual(fixture.publisher.mock_calls, [])
