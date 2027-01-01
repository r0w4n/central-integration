"""Unprivileged fixture entry point: loopback HTTP to one mounted Unix socket."""

import json
import os
import select
import socket
import socketserver
import subprocess
import sys
import threading
from pathlib import Path


class Relay(socketserver.BaseRequestHandler):
    def handle(self):
        with socket.socket(socket.AF_UNIX) as upstream:
            upstream.settimeout(10)
            upstream.connect(self.server.gateway)
            sources = {self.request: upstream, upstream: self.request}
            while True:
                ready, _, _ = select.select(sources, [], [], 10)
                if not ready:
                    return
                for source in ready:
                    data = source.recv(16_384)
                    if not data:
                        return
                    sources[source].sendall(data)


def run(binary, gateway, *, check_container):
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
    if any(name in os.environ for name in ("FIXTURE_PROVIDER_KEY", "GITHUB_TOKEN", "PUBLISHER_TOKEN")):
        raise RuntimeError("Unexpected credentials in sandbox environment.")

    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), Relay) as relay:
        relay.daemon_threads = True
        relay.gateway = gateway
        threading.Thread(target=relay.serve_forever, daemon=True).start()
        with Path("opencode.json").open("x") as config:
            json.dump({
                "permissions": [
                    {"action": "*", "resource": "*", "effect": "deny"},
                    {"action": "edit", "resource": "app.py", "effect": "allow"},
                    {"action": "shell", "resource": "python3 -m unittest discover -s tests -v", "effect": "allow"},
                ],
                "providers": {"fixture": {
                    "name": "Isolated fake fixture",
                    "env": ["FIXTURE_GATEWAY_KEY"],
                    "package": "@opencode/ai/providers/openai-compatible",
                    "settings": {
                        "baseURL": f"http://127.0.0.1:{relay.server_address[1]}/v1",
                        "headerTimeout": 9_000,
                        "chunkTimeout": 9_000,
                        "timeout": 12_000,
                    },
                    "models": {"stage-a": {"name": "Stage A", "limit": {"context": 8192, "output": 128}}},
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
            result = subprocess.run(
                [binary, "run", "--standalone", "--format", "json", "--model", "fixture/stage-a",
                 "Use the provided fixture tools to correct the sign helper and run the fixture test."],
                env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=45,
            )
            if result.returncode or len(result.stdout.encode()) > 128_000:
                raise RuntimeError("OpenCode did not complete within fixture policy.")
            events = [json.loads(line) for line in result.stdout.splitlines()]
            if not any(event.get("part", {}).get("text") == "FAKE_PROVIDER_OK" for event in events):
                raise RuntimeError("OpenCode did not report the verified fixture completion.")
            print("Bounded OpenCode process reported the fixture completion.", flush=True)
        finally:
            Path("opencode.json").unlink(missing_ok=True)
            relay.shutdown()


if __name__ == "__main__":
    try:
        run(sys.argv[1], sys.argv[2], check_container=sys.argv[3] == "container")
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"Sandbox did not complete: {type(error).__name__}", file=sys.stderr)
        sys.exit(1)
