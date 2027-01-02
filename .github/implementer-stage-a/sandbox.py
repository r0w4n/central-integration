"""Unprivileged fixture entry point: loopback HTTP to one mounted Unix socket."""

import json
import os
import select
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading
from pathlib import Path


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
            raise RuntimeError("Expected an isolated loopback-only network.")
        if any(Path(path).exists() for path in ("/var/run/docker.sock", "/workspace/.git", "/private-fixture")):
            raise RuntimeError("Unexpected authority mounted in the sandbox.")
        with socket.socket() as outbound:
            outbound.settimeout(1)
            if outbound.connect_ex(("192.0.2.1", 80)) == 0:
                raise RuntimeError("The sandbox has an external route.")
        print("Sandbox has loopback only, no host socket, and no publisher checkout.", flush=True)
    if any(name in os.environ for name in (
        "FIXTURE_PROVIDER_KEY", "OPENCODE_GO_API_KEY", "XKIRO_API_KEY", "OPENROUTER_API_KEY",
        "GITHUB_TOKEN", "JOURNAL_TOKEN", "PUBLISHER_TOKEN",
    )):
        raise RuntimeError("Unexpected credentials in sandbox environment.")

    model, context, output = "stage-a", 8192, 128
    prompt = "Use the provided fixture tools to correct the sign helper and run the fixture test."
    budget_ms = 12_000
    probe = False
    if work_order:
        order = json.loads(Path(work_order).read_text())
        model, context, output, prompt = order["model"], order["context"], order["output"], order["prompt"]
        budget_ms = order["wall_seconds"] * 1000 + 2000
        probe = order.get("probe") is True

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
                result = subprocess.run(
                    [binary, "run", "--standalone", "--format", "json", "--model", f"fixture/{model}", prompt],
                    env=env, stdout=transcript, stderr=subprocess.DEVNULL,
                    timeout=360 if work_order else 45,
                )
                size = transcript.tell()
                if result.returncode or not 0 < size < 256_000:
                    raise RuntimeError("OpenCode did not complete within fixture policy.")
                transcript.seek(0)
                events = [json.loads(line) for line in transcript]
            if any(event.get("type") == "error" for event in events):
                raise RuntimeError("OpenCode reported an error.")
            if work_order:
                if not any(event.get("type") == "step_finish" and event.get("part", {}).get("reason") == "stop"
                           for event in events):
                    raise RuntimeError("Missing tool-loop completion.")
                if probe and not any(event.get("type") == "text" and event.get("part", {}).get("text")
                                     for event in events):
                    raise RuntimeError("No verified OpenCode Free probe text.")
            elif not any(event.get("part", {}).get("text") == "FAKE_PROVIDER_OK" for event in events):
                raise RuntimeError("OpenCode did not report the verified fixture completion.")
            print("Bounded OpenCode process reported the fixture completion.", flush=True)
        finally:
            Path("opencode.json").unlink(missing_ok=True)
            relay.shutdown()


if __name__ == "__main__":
    try:
        run(sys.argv[1], sys.argv[2], check_container=sys.argv[3] == "container",
            work_order=sys.argv[4] if len(sys.argv) > 4 else None)
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"Sandbox did not complete: {type(error).__name__}", file=sys.stderr)
        sys.exit(1)
