"""Unprivileged fixture entry point: loopback HTTP to one mounted Unix socket."""

import json
import os
import re
import select
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading
from pathlib import Path


EVIDENCE_PREFIX = "SANDBOX_EVIDENCE "
EVENT_TYPES = {
    "step_start", "step_finish", "text", "tool_call", "tool_result", "error", "retry", "reasoning",
}
NAME_RE = re.compile(r"[A-Za-z][A-Za-z0-9_.-]{0,63}")
MAX_TRANSCRIPT = 256_000


class SandboxFailure(RuntimeError):
    def __init__(self, category, code, **detail):
        super().__init__(f"{category}: {code}")
        self.evidence = evidence_row(category, code, **detail)


def evidence_row(category, code, **detail):
    # Only fixed codes and bounded counters cross the sandbox boundary. Never
    # include messages, headers, credentials, paths, prompts or candidate text.
    row = {
        "schema": 1, "category": category, "code": code,
        "opencode_returncode": None, "transcript_bytes": 0,
        "event_count": 0, "error_events": 0, "retry_events": 0,
        "step_finish_stop": False, "last_event": None,
        "error_types": [], "error_statuses": [],
    }
    row.update(detail)
    return row


def events_summary(events):
    summary = {
        "event_count": len(events), "error_events": 0, "retry_events": 0,
        "step_finish_stop": False, "last_event": None,
        "error_types": [], "error_statuses": [],
    }
    for event in events:
        if not isinstance(event, dict):
            continue
        kind = event.get("type")
        if kind == "error":
            summary["error_events"] += 1
        elif kind == "retry":
            summary["retry_events"] += 1
        summary["last_event"] = kind if isinstance(kind, str) and kind in EVENT_TYPES else "other"
        if kind in ("error", "retry") and isinstance(event.get("error"), dict):
            error = event["error"]
            name = error.get("type")
            if (isinstance(name, str) and NAME_RE.fullmatch(name)
                    and name not in summary["error_types"] and len(summary["error_types"]) < 4):
                summary["error_types"].append(name)
            status = error.get("status")
            if (type(status) is int and 100 <= status <= 599
                    and status not in summary["error_statuses"] and len(summary["error_statuses"]) < 4):
                summary["error_statuses"].append(status)
        part = event.get("part")
        if kind == "step_finish" and isinstance(part, dict) and part.get("reason") == "stop":
            summary["step_finish_stop"] = True
    return summary


class Relay(socketserver.BaseRequestHandler):
    def handle(self):
        with socket.socket(socket.AF_UNIX) as upstream:
            upstream.settimeout(self.server.idle)
            self.request.settimeout(self.server.idle)
            upstream.connect(self.server.gateway)
            sources = {self.request: upstream, upstream: self.request}
            while True:
                ready, _, _ = select.select(sources, [], [], self.server.idle)
                if not ready:
                    return
                for source in ready:
                    data = source.recv(16_384)
                    if not data:
                        return
                    sources[source].sendall(data)


def run(binary, gateway, *, check_container, work_order=None):
    # The macOS developer smoke does not claim container isolation.
    if check_container:
        if set(os.listdir("/sys/class/net")) != {"lo"}:
            raise SandboxFailure("sandbox_setup", "network_not_isolated")
        if any(Path(path).exists() for path in ("/var/run/docker.sock", "/workspace/.git", "/private-fixture")):
            raise SandboxFailure("sandbox_setup", "authority_mounted")
        with socket.socket() as outbound:
            outbound.settimeout(1)
            if outbound.connect_ex(("192.0.2.1", 80)) == 0:
                raise SandboxFailure("sandbox_setup", "external_route")
        print("Sandbox has loopback only, no host socket, and no publisher checkout.", flush=True)
    if any(name in os.environ for name in (
        "FIXTURE_PROVIDER_KEY", "OPENCODE_GO_API_KEY", "XKIRO_API_KEY", "OPENROUTER_API_KEY",
        "GITHUB_TOKEN", "JOURNAL_TOKEN", "PUBLISHER_TOKEN",
    )):
        raise SandboxFailure("sandbox_setup", "credential_in_environment")

    model, context, output = "stage-a", 8192, 128
    prompt = "Use the provided fixture tools to correct the sign helper and run the fixture test."
    budget_ms = 12_000
    probe = False
    if work_order:
        try:
            order = json.loads(Path(work_order).read_text())
            model, context, output, prompt = order["model"], order["context"], order["output"], order["prompt"]
            budget_ms = order["wall_seconds"] * 1000 + 2000
            probe = order.get("probe") is True
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise SandboxFailure("sandbox_config", "invalid_order") from error

    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), Relay) as relay:
        relay.daemon_threads = True
        relay.gateway = gateway
        relay.idle = budget_ms / 1000
        threading.Thread(target=relay.serve_forever, daemon=True).start()
        with Path("opencode.json").open("x") as config:
            json.dump({
                "permissions": [{"action": "*", "resource": "*", "effect": "deny"}] + ([] if probe else [
                    {"action": "read", "resource": "app.py", "effect": "allow"},
                    {"action": "read", "resource": "tests/test_app.py", "effect": "allow"},
                    {"action": "edit", "resource": "app.py", "effect": "allow"},
                    {"action": "edit", "resource": "tests/test_app.py", "effect": "allow"},
                    {"action": "shell", "resource": "python3 -m unittest discover -s tests -v", "effect": "allow"},
                ]),
                "providers": {"fixture": {
                    "name": "Isolated fixture gateway",
                    "env": ["FIXTURE_GATEWAY_KEY"],
                    "package": "@opencode/ai/providers/openai-compatible",
                    "settings": {
                        "baseURL": f"http://127.0.0.1:{relay.server_address[1]}/v1",
                        "headerTimeout": budget_ms,
                        "chunkTimeout": budget_ms,
                        "timeout": budget_ms,
                    },
                    "models": {model: {"name": model, "limit": {"context": context, "output": output},
                                       "compatibility": {"reasoningField": "reasoning_content"}}},
                }},
            }, config)
        try:
            env = {
                "PATH": os.environ["PATH"],
                "HOME": os.environ["HOME"],
                "FIXTURE_GATEWAY_KEY": "fixture-route-only",
                "PYTHONDONTWRITEBYTECODE": "1",
            }
            Path(env["HOME"]).mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryFile() as transcript:
                try:
                    result = subprocess.run(
                        [binary, "run", "--standalone", "--format", "json", "--model", f"fixture/{model}", prompt],
                        env=env, stdout=transcript, stderr=subprocess.DEVNULL,
                        timeout=360 if work_order else 45,
                    )
                except subprocess.TimeoutExpired as error:
                    raise SandboxFailure(
                        "local_opencode", "opencode_timeout",
                        transcript_bytes=min(transcript.tell(), 10_000_000),
                    ) from error
                returncode = result.returncode
                size = transcript.tell()
                detail = {"opencode_returncode": returncode, "transcript_bytes": min(size, 10_000_000)}
                events = None
                if 0 < size < MAX_TRANSCRIPT:
                    transcript.seek(0)
                    try:
                        events = [json.loads(line) for line in transcript]
                    except (ValueError, UnicodeDecodeError) as error:
                        raise SandboxFailure("local_opencode", "invalid_event_json", **detail) from error
                    detail.update(events_summary(events))
                if returncode:
                    raise SandboxFailure("local_opencode", "opencode_exit", **detail)
                if size == 0:
                    raise SandboxFailure("local_opencode", "opencode_empty_output", **detail)
                if size >= MAX_TRANSCRIPT:
                    raise SandboxFailure("local_opencode", "opencode_oversized_output", **detail)
                if any(isinstance(event, dict) and event.get("type") == "error" for event in events):
                    raise SandboxFailure("local_opencode", "opencode_error_event", **detail)
                if work_order:
                    if not detail["step_finish_stop"]:
                        raise SandboxFailure("local_opencode", "missing_step_finish", **detail)
                    if probe and not any(
                        isinstance(event, dict) and event.get("type") == "text"
                        and isinstance(event.get("part"), dict) and event["part"].get("text")
                        for event in events
                    ):
                        raise SandboxFailure("local_opencode", "missing_probe_text", **detail)
                elif not any(
                    isinstance(event, dict) and isinstance(event.get("part"), dict)
                    and event["part"].get("text") == "FAKE_PROVIDER_OK" for event in events
                ):
                    raise SandboxFailure("local_opencode", "missing_fixture_completion", **detail)
            code = "probe_completed" if probe else "completed"
            print("Bounded OpenCode process reported the fixture completion.", flush=True)
            print(EVIDENCE_PREFIX + json.dumps(evidence_row("ok", code, **detail),
                                               sort_keys=True, separators=(",", ":")),
                  file=sys.stderr, flush=True)
        finally:
            Path("opencode.json").unlink(missing_ok=True)
            relay.shutdown()


def failure_evidence(error):
    if isinstance(error, SandboxFailure):
        return error.evidence
    if isinstance(error, subprocess.TimeoutExpired):
        return evidence_row("local_opencode", "opencode_timeout")
    if isinstance(error, OSError):
        return evidence_row("sandbox_local", "os_error")
    if isinstance(error, ValueError):
        return evidence_row("sandbox_local", "value_error")
    if isinstance(error, subprocess.SubprocessError):
        return evidence_row("sandbox_local", "subprocess_error")
    return evidence_row("sandbox_local", "local_error")


if __name__ == "__main__":
    try:
        run(sys.argv[1], sys.argv[2], check_container=sys.argv[3] == "container",
            work_order=sys.argv[4] if len(sys.argv) > 4 else None)
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as error:
        print(EVIDENCE_PREFIX + json.dumps(failure_evidence(error), sort_keys=True, separators=(",", ":")),
              file=sys.stderr, flush=True)
        kind = "RuntimeError" if isinstance(error, RuntimeError) else type(error).__name__
        print(f"Sandbox did not complete: {kind}", file=sys.stderr)
        sys.exit(1)
