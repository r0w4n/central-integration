import http.client
import json
import multiprocessing
import sqlite3
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".github/implementer-stage-a"))
from free_pool import CatalogueError, POOL, verify_key, verify_record
from gateway import Gateway, Ledger, Limits, MODEL, ROUTE, Refused
from live_trial import Refused as LiveRefused, Trial, rotation_reason, validate_candidate
from probe import (
    CANDIDATE_APP, FIXTURE_TEST, PROVIDER_SENTINEL, FakeProvider, UnixHTTP, read_candidate, serving,
)


def post(path, *, route=ROUTE, claimed_length=None, **overrides):
    request = {"model": MODEL, "stream": True, "messages": [{"role": "user", "content": "fixture"}]}
    request.update(overrides)
    connection = UnixHTTP(path)
    try:
        headers = {
            "Content-Type": "application/json", "Authorization": "Bearer sandbox-only",
        }
        body = json.dumps(request)
        if claimed_length is not None:
            headers["Content-Length"] = str(claimed_length)
            body = None
        connection.request("POST", route, body=body, headers=headers)
        response = connection.getresponse()
        return response.status, response.read()
    finally:
        connection.close()


def crashable_gateway(path, ledger, upstream, ready):
    with Gateway(path, ledger, "interrupted", upstream, PROVIDER_SENTINEL) as gateway:
        ready.set()
        gateway.serve_forever()


class SubstrateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir="/tmp")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.limits = Limits()
        self.ledger = Ledger(self.root / "ledger", "stage-a-test", self.limits)
        self.ledger.initialize()

    def test_invalid_routes_and_models_do_not_consume_allowance(self):
        with serving(FakeProvider()) as provider:
            path = self.root / "socket"
            with serving(Gateway(path, self.ledger, "first", provider.server_address, PROVIDER_SENTINEL)):
                rejected = [
                    post(path, route="/unmetered"), post(path, model="fallback"), post(path, stream=False),
                    post(path, claimed_length=self.limits.input_bytes + 1),
                    post(path, n=2), post(path, unknown_opt=True),
                ]
                for status, body in rejected:
                    self.assertEqual(status, 400)
                    self.assertNotIn(PROVIDER_SENTINEL.encode(), body)
                self.assertEqual(self.ledger.evidence(), [])
                self.assertFalse(provider.accepted.is_set())
                status, body = post(path, max_tokens=100_000)
                self.assertEqual(status, 200)
                self.assertIn(b"data: [DONE]", body)
                self.assertEqual(self.ledger.evidence(), [("first", self.limits.liability, 43)])

    def test_bad_streams_do_not_release_reservations_or_emit_completion(self):
        for mode in ("truncated", "oversized", "stall"):
            with self.subTest(mode=mode), serving(FakeProvider(mode)) as provider:
                path = self.root / mode
                with serving(Gateway(path, self.ledger, mode, provider.server_address, PROVIDER_SENTINEL)):
                    status, body = post(path)
                self.assertIn(status, (200, 502))
                self.assertNotIn(b"data: [DONE]", body)
                self.assertEqual(self.ledger.evidence()[-1], (mode, self.limits.liability, None))
                provider.resume.set()
        self.assertEqual(len(self.ledger.evidence()), 3)

    def test_concurrent_requests_share_the_generation_call_cap(self):
        def reserve(number):
            try:
                return self.ledger.reserve(f"worker-{number}")
            except Refused:
                return None

        with ThreadPoolExecutor(max_workers=8) as pool:
            acquired = [request for request in pool.map(reserve, range(12)) if request is not None]
        self.assertEqual(len(set(acquired)), self.limits.calls)
        self.ledger.settle(acquired[0], 0)
        with self.assertRaises(Refused):
            self.ledger.settle(acquired[0], 0)
        with self.assertRaises(Refused):
            self.ledger.reserve("replacement-rung")

    def test_gateway_killed_after_acceptance_retains_maximum_spend(self):
        limits = Limits(spend=1_200)
        ledger = Ledger(self.root / "crash-ledger", "crash-case", limits)
        ledger.initialize()
        path = self.root / "crash"
        context = multiprocessing.get_context("spawn")
        ready = context.Event()
        with serving(FakeProvider("stall")) as provider, ThreadPoolExecutor(1) as pool:
            child = context.Process(target=crashable_gateway, args=(path, ledger, provider.server_address, ready))
            child.start()
            try:
                self.assertTrue(ready.wait(8))
                sending = pool.submit(post, path)
                self.assertTrue(provider.accepted.wait(8))
                self.assertEqual(ledger.evidence(), [("interrupted", limits.liability, None)])
                child.kill()
                child.join(8)
                self.assertIsNotNone(child.exitcode)
                with self.assertRaises((OSError, http.client.HTTPException)):
                    sending.result(timeout=8)
            finally:
                if child.is_alive():
                    child.kill()
                    child.join(8)
                provider.resume.set()

        reopened = Ledger(ledger.path, "crash-case", limits)
        with serving(FakeProvider()) as provider:
            another_socket = self.root / "replacement"
            with serving(Gateway(another_socket, reopened, "next-rung", provider.server_address, PROVIDER_SENTINEL)):
                status, _ = post(another_socket)
            self.assertEqual(status, 403)
            self.assertFalse(provider.accepted.is_set())
        self.assertEqual(reopened.evidence(), [("interrupted", limits.liability, None)])
        with self.assertRaises(Refused):
            Ledger(ledger.path, "crash-case", Limits()).reserve("changed-terms")
        with self.assertRaises(sqlite3.Error):
            Ledger(self.root / "missing", "crash-case", limits).reserve("missing-ledger")
        self.assertFalse((self.root / "missing").exists())

    def test_trusted_capture_refuses_paths_types_sizes_and_credential_markers(self):
        work = self.root / "work"
        (work / "tests").mkdir(parents=True)
        test = work / "tests/test_sign.py"
        test.write_text(FIXTURE_TEST)
        app = work / "app.py"
        app.write_text(CANDIDATE_APP)
        self.assertEqual(read_candidate(work)["app.py"], CANDIDATE_APP)

        (work / ".github").mkdir()
        with self.assertRaises(Refused):
            read_candidate(work)
        (work / ".github").rmdir()
        app.unlink()
        app.symlink_to(test)
        with self.assertRaises(Refused):
            read_candidate(work)
        app.unlink()
        for text in ("x" * 4097, PROVIDER_SENTINEL):
            app.write_text(text)
            with self.assertRaises(Refused):
                read_candidate(work)

    def test_live_price_and_route_require_the_pinned_catalog_contract(self):
        xkiro, opencode, router = POOL
        models = {
            xkiro.name: {
                "id": xkiro.model, "access_tier": "free", "owned_by": "qwen", "modality": "chat",
                "context_length": xkiro.context, "max_output_tokens": xkiro.output,
                "capabilities": {"tools": True},
                "pricing": {"currency": "USD", "unit": "per_1m_tokens", "input": 0, "output": 0},
            },
            opencode.name: {
                "id": opencode.model, "canonical_id": opencode.identity, "owned_by": "opencode",
                "family": "deepseek-flash-free", "api": {"chat-completions": {"base_url": opencode.base}},
                "limit": {"context": opencode.context, "output": opencode.output},
                "cost": {"text": {"input": {"price": 0, "cache": {"read": 0}}, "output": {"price": 0}}},
            },
            router.name: {
                "id": router.model, "canonical_slug": router.identity, "supported_parameters": ["tools"],
                "context_length": router.context, "pricing": {"prompt": "0", "completion": "0"},
                "top_provider": {"context_length": router.context, "max_completion_tokens": router.output},
            },
        }
        for rung, name, update in (
            (xkiro, "access_tier", "paid"),
            (opencode, "id", "deepseek-v4.1-flash"),
            (opencode, "api", {"chat-completions": {"base_url": "https://opencode.ai/inference/go/openai/v1"}}),
            (router, "pricing", {"prompt": "0", "completion": "0", "request": "0.01"}),
        ):
            verify_record(rung, models[rung.name])
            with self.subTest(rung=rung.name, drift=name), self.assertRaises(CatalogueError):
                variant = deepcopy(models[rung.name])
                variant[name] = update
                verify_record(rung, variant)

    def test_paid_key_paths_fail_closed_before_assignment(self):
        with patch("free_pool.fetch_record", return_value={"billing": "wallet", "access": {"available": True}}):
            with self.assertRaises(CatalogueError):
                verify_key(POOL[0], "fixture-key")
        with patch("free_pool.fetch_json", return_value={
            "limit": 0, "limit_remaining": 0, "limit_reset": None, "include_byok_in_limit": True,
        }) as info:
            verify_key(POOL[2], "fixture-key")
            info.return_value["limit"] = None
            with self.assertRaises(CatalogueError):
                verify_key(POOL[2], "fixture-key")
        self.assertFalse(POOL[2].request_options["provider"]["allow_fallbacks"])
        self.assertEqual(set(POOL[2].request_options["provider"]["max_price"].values()), {0})

    def test_upstream_403_is_infrastructure_and_does_not_retry_the_rung(self):
        with serving(FakeProvider("auth")) as provider:
            path = self.root / "auth"
            with serving(Gateway(path, self.ledger, "blocked", provider.server_address, PROVIDER_SENTINEL,
                                 free_only=True)) as gateway:
                self.assertEqual(post(path)[0], 403)
                self.assertEqual(post(path)[0], 403)
                self.assertEqual(rotation_reason(1, gateway, unchanged=True), "auth")
                self.assertIsNone(rotation_reason(0, gateway, unchanged=True))
                self.assertIsNone(rotation_reason(1, gateway, unchanged=False))
                self.assertEqual(self.ledger.evidence(), [("blocked", self.limits.liability, None)])

    def test_controller_probes_opencode_before_assignment_and_rotates_on_403(self):
        trial = object.__new__(Trial)
        trial.records = {}
        trial.authority = Mock()
        trial.journal = Mock()
        runner = Mock()
        source = {"app.py": "starting"}
        files = {"app.py": "revised"}
        denied = SimpleNamespace(infrastructure_failure="auth", policy_failure=False)
        confirmed = SimpleNamespace(infrastructure_failure=None, policy_failure=False)
        runner.execute.side_effect = [(1, denied, [("xkiro", 1, None)]),
                                      (1, denied, [("opencode:probe", 1, None)]),
                                      (0, confirmed, [("openrouter", 1, 1)])]
        runner.ledger.evidence.side_effect = [
            [("xkiro", 1, None)],
            [("xkiro", 1, None), ("opencode:probe", 1, None)],
        ]
        with patch("live_trial.verify_key"), patch("live_trial.read_work", side_effect=[source, source, files]):
            chosen, actual = trial.select_rung(runner, "head", "prompt", source,
                                                {rung.name: f"{rung.name}-fixture-key" for rung in POOL})
        self.assertIs(chosen, POOL[2])
        self.assertEqual(actual, files)
        self.assertEqual(
            [call.args[0] for call in trial.journal.call_args_list],
            ["assigned-xkiro", "rotated-xkiro", "probe-opencode", "rotated-opencode", "assigned-openrouter"],
        )
        self.assertTrue(runner.execute.call_args_list[1].kwargs["probe"])
        self.assertEqual([call.args[1] for call in runner.execute.call_args_list],
                         ["xkiro-fixture-key", "opencode-fixture-key", "openrouter-fixture-key"])

    def test_quality_failure_does_not_rotate(self):
        gateway = SimpleNamespace(infrastructure_failure=None, policy_failure=True)
        self.assertIsNone(rotation_reason(1, gateway, unchanged=True))

    def test_live_candidate_can_add_slice_but_cannot_change_existing_code_or_tests(self):
        base = {
            "app.py": "def sign(n):\n    return n\n",
            "tests/test_app.py": "class ApplicationTests:\n    def test_sign(self):\n        assert True\n",
        }
        candidate = {
            "app.py": base["app.py"] + "\ndef euclidean_divmod(a, b):\n    return divmod(a, b)\n",
            "tests/test_app.py": base["tests/test_app.py"] + "\n    def test_euclidean(self):\n        assert True\n",
        }
        validate_candidate(candidate, base)
        for changed in (
            {**candidate, "app.py": candidate["app.py"].replace("return n", "return -n")},
            {**candidate, "tests/test_app.py": candidate["tests/test_app.py"].replace("test_sign", "ignored_sign")},
            {**candidate, ".github/workflows/extra.yml": "unexpected"},
        ):
            with self.assertRaises(LiveRefused):
                validate_candidate(changed, base)
