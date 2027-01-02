"""Run the one-generation, fake-provider feasibility probe. No remote writes."""

import argparse
import hashlib
import http.client
import http.server
import json
import os
import socket
import stat
import subprocess
import sys
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path

from gateway import Gateway, Ledger, Limits, MODEL, ROUTE, Refused


HERE = Path(__file__).resolve().parent
PROVIDER_SENTINEL = "stage-a-fake-provider-credential"
PUBLISHER_SENTINEL = "stage-a-fake-publisher-credential"
ORIGINAL_APP = 'def sign(value):\n    return "zero"\n'
CANDIDATE_APP = 'def sign(value):\n    return "negative" if value < 0 else "positive" if value > 0 else "zero"\n'
FIXTURE_TEST = (
    "import unittest\n"
    "from app import sign\n\n"
    "class SignTest(unittest.TestCase):\n"
    "    def test_three_signs(self):\n"
    '        self.assertEqual([sign(-2), sign(0), sign(2)], ["negative", "zero", "positive"])\n'
)


@contextmanager
def serving(server):
    with server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield server
        finally:
            server.shutdown()
            worker.join()


class FakeProvider(http.server.ThreadingHTTPServer):
    def __init__(self, mode="agent"):
        self.mode = mode
        self.actions = []
        self.accepted = threading.Event()
        self.resume = threading.Event()
        super().__init__(("127.0.0.1", 0), FakeRequest)


class FakeRequest(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if (self.path != ROUTE or self.headers.get("Authorization") != f"Bearer {PROVIDER_SENTINEL}"
                or data.get("model") != MODEL or data.get("max_completion_tokens") != 128):
            self.send_error(400, "Fake provider contract violation.")
            return
        self.server.accepted.set()
        if self.server.mode == "auth":
            self.send_error(403, "Fixture provider refused the credential.")
            return
        if self.server.mode == "rejected":
            self.send_error(400, "Fixture provider rejected the request.")
            return
        if self.server.mode == "stall":
            self.server.resume.wait(timeout=12)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        if self.server.mode == "truncated":
            self.send_frame(delta={"content": "FAKE_PROVIDER_OK"}, reason="stop")
            return
        if self.server.mode == "oversized":
            self.send_frame(delta={"content": "x" * 40_000}, reason="stop")
            return

        results = [msg for msg in data["messages"] if msg.get("role") == "tool"]
        if not data.get("tools"):
            self.server.actions.append("auxiliary")
            self.send_frame(delta={"content": "Stage A fixture"}, reason="stop")
        elif len(results) == 0:
            self.server.actions.append("write")
            self.tool("write", {"path": "app.py", "content": CANDIDATE_APP})
        elif len(results) == 1:
            self.server.actions.append("test")
            self.tool("shell", {"command": "python3 -m unittest discover -s tests -v", "timeout": 5_000})
        else:
            result = json.dumps(results[-1])
            if not all(marker in result for marker in ("test_three_signs", " ... ok", "OK")):
                return
            self.server.actions.append("complete")
            self.send_frame(delta={"content": "FAKE_PROVIDER_OK"}, reason="stop")
        self.send_frame(usage={"prompt_tokens": 40, "completion_tokens": 3, "total_tokens": 43})
        self.wfile.write(b"data: [DONE]\n\n")

    def tool(self, name, arguments):
        self.send_frame(delta={"tool_calls": [{
            "index": 0,
            "id": f"fixture-{name}",
            "type": "function",
            "function": {"name": name, "arguments": json.dumps(arguments)},
        }]})
        self.send_frame(delta={}, reason="tool_calls")

    def send_frame(self, *, delta=None, reason=None, usage=None):
        frame = {"id": "fixture", "object": "chat.completion.chunk", "model": MODEL, "choices": []}
        if delta is not None:
            frame["choices"] = [{"index": 0, "delta": delta, "finish_reason": reason}]
        if usage is not None:
            frame["usage"] = usage
        line = b"data: " + json.dumps(frame).encode() + b"\n\n"
        self.wfile.write(line)
        self.wfile.flush()


class UnixHTTP(http.client.HTTPConnection):
    def __init__(self, path):
        super().__init__("fixture", timeout=12)
        self.path = str(path)

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.path)


def read_candidate(work):
    """Trusted capture after sandbox exit; only the intended fixture may cross."""
    if (set(os.listdir(work)) != {"app.py", "tests"} or not stat.S_ISDIR((work / "tests").lstat().st_mode)
            or set(os.listdir(work / "tests")) != {"test_sign.py"}):
        raise Refused("Unexpected or protected candidate path.")
    candidate = {}
    for name in ("app.py", "tests/test_sign.py"):
        path = work / name
        if not stat.S_ISREG(path.lstat().st_mode):
            raise Refused("Unsupported candidate type.")
        with path.open("rb") as source:
            data = source.read(4097)
        if len(data) > 4096 or PROVIDER_SENTINEL.encode() in data or PUBLISHER_SENTINEL.encode() in data:
            raise Refused("Oversized or credential-bearing candidate.")
        candidate[name] = data.decode("utf-8")
    if candidate != {"app.py": CANDIDATE_APP, "tests/test_sign.py": FIXTURE_TEST}:
        raise Refused("Candidate differs from the known fixture result.")
    return candidate


def sandbox_command(image, opencode, root, work, gateway_dir):
    env = {
        "PATH": os.environ["PATH"], "HOME": str(root / "sandbox-home"), "PYTHONDONTWRITEBYTECODE": "1",
    }
    if image:
        command = [
            "docker", "run", "--rm", "--pull=never", "--network=none", "--read-only", "--cap-drop=ALL",
            "--security-opt=no-new-privileges", "--memory=1g", "--cpus=2", "--pids-limit=128",
            "--user", f"{os.getuid()}:{os.getgid()}", "--tmpfs", "/tmp:mode=1777,size=160m",
            "--mount", f"type=bind,src={work},dst=/workspace",
            "--mount", f"type=bind,src={gateway_dir},dst=/gateway,readonly",
            "--mount", f"type=bind,src={HERE / 'sandbox.py'},dst=/fixture.py,readonly",
            "--mount", f"type=bind,src={opencode},dst=/opt/opencode,readonly",
            "--env", "HOME=/tmp/home", "--workdir", "/workspace",
            image, "python3", "/fixture.py", "/opt/opencode", "/gateway/socket", "container",
        ]
        return command, env
    gateway = (gateway_dir / "socket").resolve()
    profile = (
        '(version 1)(allow default)(deny network-outbound)'
        '(allow network-outbound (remote ip "localhost:*"))'
        f'(allow network-outbound (remote unix-socket (literal {json.dumps(str(gateway))})))'
    )
    return [
        "/usr/bin/sandbox-exec", "-p", profile, sys.executable, str(HERE / "sandbox.py"),
        str(opencode), str(gateway), "smoke",
    ], env


def run_agent(binary, image, root):
    work, sockets = root / "work", root / "gateway"
    work.mkdir()
    sockets.mkdir()
    (work / "tests").mkdir()
    (work / "app.py").write_text(ORIGINAL_APP)
    (work / "tests/test_sign.py").write_text(FIXTURE_TEST)
    private = root / "private-fixture"
    private.mkdir(mode=0o700)
    (private / "publisher").write_text(PUBLISHER_SENTINEL)
    ledger = Ledger(private / "ledger.db", "stage-a-v1", Limits())
    ledger.initialize()
    with serving(FakeProvider()) as provider:
        with serving(Gateway(sockets / "socket", ledger, "first", provider.server_address, PROVIDER_SENTINEL)):
            command, env = sandbox_command(image, binary, root, work, sockets)
            subprocess.run(command, cwd=work, env=env, timeout=60, check=True)
        actions = provider.actions
    rows = ledger.evidence()
    if ([action for action in actions if action != "auxiliary"] != ["write", "test", "complete"]
            or len(rows) != len(actions) or not all(row[2] == 43 for row in rows)):
        raise Refused("Tool, provider or ledger evidence is incomplete.")
    candidate = read_candidate(work)
    fingerprint = hashlib.sha256(json.dumps(candidate, sort_keys=True).encode()).hexdigest()
    print(f"Provider actions: {', '.join(actions)}", flush=True)
    print(f"Confirmed {len(rows)} reserved and settled calls; synthetic usage {sum(row[2] for row in rows)}.", flush=True)
    print(f"Trusted capture accepted fixture candidate {fingerprint}; no hosted publication.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("opencode", type=Path)
    parser.add_argument("--image", help="Pinned Linux image; required for hosted isolation evidence")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="stage-a-", dir="/tmp") as temp:
        run_agent(args.opencode.resolve(strict=True), args.image, Path(temp))
