"""A metered Unix-socket gateway for the fixed OpenCode feasibility trial."""

import http.client
import http.server
import json
import os
import socket
import socketserver
import sqlite3
import threading
import time
from contextlib import closing
from dataclasses import asdict, dataclass
from pathlib import Path

from free_pool import infrastructure_status, is_zero


MODEL = "stage-a"
ROUTE = "/v1/chat/completions"


class Refused(Exception):
    pass


def text_message(message):
    if not isinstance(message, dict):
        return False
    content = message.get("content")
    return content is None or isinstance(content, str) or (
        isinstance(content, list) and all(
            isinstance(part, dict) and set(part) == {"type", "text"}
            and part["type"] == "text" and isinstance(part["text"], str)
            for part in content
        )
    )


@dataclass(frozen=True)
class Limits:
    calls: int = 5
    spend: int = 6_000  # synthetic micro-units; deliberately not a live-provider price
    input_tokens: int = 1_024  # hard input bound of the instrumented fake provider
    output_tokens: int = 128
    input_bytes: int = 65_536
    output_bytes: int = 32_768
    tools_per_response: int = 4
    idle_seconds: float = 2
    wall_seconds: float = 8

    @property
    def liability(self):
        return self.input_tokens + self.output_tokens


class Ledger:
    def __init__(self, path, generation, limits):
        self.path = Path(path).absolute()
        self.identity = (generation, json.dumps(asdict(limits), sort_keys=True))
        self.limits = limits

    def initialize(self):
        # Admission is a distinct trusted operation. Existing or incomplete
        # state is never replaced; a worker cannot reopen a budget by retrying.
        fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
        with closing(self.connect()) as db, db:
            db.execute("CREATE TABLE grant_identity(generation TEXT, terms TEXT)")
            db.execute("INSERT INTO grant_identity VALUES (?, ?)", self.identity)
            db.execute("CREATE TABLE request(id INTEGER PRIMARY KEY, attempt TEXT, reserved INTEGER, usage INTEGER)")
        parent = os.open(self.path.parent, os.O_RDONLY)
        try:
            os.fsync(parent)
        finally:
            os.close(parent)

    def connect(self):
        db = sqlite3.connect(f"{self.path.as_uri()}?mode=rw", uri=True, timeout=2)
        db.execute("PRAGMA synchronous=FULL")
        return db

    def check_identity(self, db):
        if db.execute("SELECT generation, terms FROM grant_identity").fetchall() != [self.identity]:
            raise Refused("Budget identity mismatch.")

    def reserve(self, attempt):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            self.check_identity(db)
            calls, committed = db.execute(
                "SELECT COUNT(*), COALESCE(SUM(COALESCE(usage, reserved)),0) FROM request"
            ).fetchone()
            if calls >= self.limits.calls or committed + self.limits.liability > self.limits.spend:
                raise Refused("Generation allowance exhausted.")
            return db.execute(
                "INSERT INTO request(attempt,reserved) VALUES (?,?)", (attempt, self.limits.liability)
            ).lastrowid

    def settle(self, request, usage):
        if type(usage) is not int or not 0 <= usage <= self.limits.liability:
            raise Refused("Unverified provider usage.")
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            self.check_identity(db)
            updated = db.execute(
                "UPDATE request SET usage=? WHERE id=? AND usage IS NULL", (usage, request)
            )
            if updated.rowcount != 1:
                raise Refused("Request is absent or already settled.")

    def evidence(self):
        with closing(self.connect()) as db:
            self.check_identity(db)
            return db.execute("SELECT attempt,reserved,usage FROM request ORDER BY id").fetchall()


class Gateway(socketserver.ThreadingUnixStreamServer):
    daemon_threads = False
    request_queue_size = 8

    def __init__(self, path, ledger, attempt, upstream, credential, *, model=MODEL, tls=False, route=ROUTE,
                 max_field="max_completion_tokens", request_options=None, input_cap=None, output_cap=None,
                 free_only=False):
        self.ledger = ledger
        self.attempt = attempt
        self.upstream = upstream
        self.credential = credential
        self.model = model
        self.transport = http.client.HTTPSConnection if tls else http.client.HTTPConnection
        self.route = route
        self.max_field = max_field
        self.request_options = request_options or {}
        self.input_cap = input_cap if input_cap is not None else ledger.limits.input_tokens
        self.output_cap = output_cap if output_cap is not None else ledger.limits.output_tokens
        self.free_only = free_only
        self.failure_lock = threading.Lock()
        self.infrastructure_failure = None
        self.policy_failure = False
        self.slots = threading.BoundedSemaphore(self.request_queue_size)
        super().__init__(str(path), Handler)

    def fail(self, reason=None):
        with self.failure_lock:
            if reason:
                self.infrastructure_failure = self.infrastructure_failure or reason
            else:
                self.policy_failure = True

    def reserve(self):
        with self.failure_lock:
            # An SDK retry after verified infrastructure failure may not
            # consume another upstream call for the stopped rung.
            if self.infrastructure_failure or self.policy_failure:
                raise Refused("Rung has stopped.")
            return self.ledger.reserve(self.attempt)

    def process_request(self, request, address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.slots.release()


class Handler(http.server.BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        limits = self.server.ledger.limits
        self.request.settimeout(limits.idle_seconds)
        self.deadline = time.monotonic() + limits.wall_seconds
        self.request_watchdog = threading.Timer(limits.wall_seconds, self.interrupt, (self.request,))
        self.request_watchdog.start()

    def finish(self):
        self.request_watchdog.cancel()
        super().finish()

    def log_message(self, *_):
        # Do not log request data, provider messages or headers.
        pass

    def do_POST(self):
        limits = self.server.ledger.limits
        deadline = self.deadline
        try:
            if self.path != ROUTE or self.headers.get("Transfer-Encoding") or self.headers.get("Content-Encoding"):
                raise Refused("Unsupported provider route or encoding.")
            lengths = self.headers.get_all("Content-Length", [])
            if len(lengths) != 1 or not 0 < int(lengths[0]) <= limits.input_bytes:
                raise Refused("Provider input exceeds policy.")
            data = json.loads(self.rfile.read(int(lengths[0])))
            if (not isinstance(data, dict) or data.get("model") != self.server.model or data.get("stream") is not True
                    or not isinstance(data.get("messages"), list) or "n" in data):
                raise Refused("Unsupported model, request shape or stream mode.")
            if set(data) - {"model", "stream", "messages", "tools", "stream_options",
                            "max_tokens", "max_completion_tokens"}:
                raise Refused("Unsupported request field.")
            tools = data.get("tools", [])
            if not isinstance(tools, list) or any(
                not isinstance(tool, dict) or tool.get("type") != "function" for tool in tools
            ):
                raise Refused("Only local function tools are allowed.")
            if self.server.free_only and not all(text_message(message) for message in data["messages"]):
                raise Refused("Only text messages are allowed.")
            data.pop("max_tokens", None)
            data.pop("max_completion_tokens", None)
            data[self.server.max_field] = self.server.output_cap
            data["stream_options"] = {"include_usage": True}
            data.update(self.server.request_options)
            encoded = json.dumps(data).encode()
            if len(encoded) > limits.input_bytes or time.monotonic() >= deadline:
                raise Refused("Provider request exceeds its input or wall limit.")
        except (Refused, ValueError, OSError):
            if self.server.free_only:
                self.server.fail()
            self.send_error(400, "Provider request outside fixture policy.")
            return
        try:
            request = self.server.reserve()
        except (Refused, sqlite3.Error):
            self.send_error(403, "Provider allowance unavailable.")
            return

        # No retries or redirects in this transport. The upstream is fixed by
        # the trusted fixture, and all sandbox-supplied headers stop here.
        with closing(self.server.transport(*self.server.upstream, timeout=limits.idle_seconds)) as upstream:
            started = False
            watchdog = None
            upstream_status = None
            try:
                upstream.connect()
                connection = upstream.sock
                watchdog = threading.Timer(max(0, deadline - time.monotonic()), self.interrupt, (connection,))
                watchdog.start()
                upstream.request("POST", self.server.route, body=encoded, headers={
                    "Authorization": f"Bearer {self.server.credential}",
                    "Content-Type": "application/json",
                    "Accept": "text/event-stream",
                    "User-Agent": "issue-implementer-canary/1.0",
                })
                response = upstream.getresponse()
                upstream_status = response.status
                if response.status != 200 or response.headers.get_content_type() != "text/event-stream":
                    raise Refused("Unverified upstream response.")
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                started = True
                self.stream(response, request, deadline)
            except (Refused, ValueError, OSError, http.client.HTTPException, sqlite3.Error) as error:
                # The open reservation remains charged. Never send [DONE] on
                # ambiguous transport or validation failure.
                if self.server.free_only:
                    reason = infrastructure_status(upstream_status) if upstream_status is not None else None
                    if reason is None and (
                        isinstance(error, TimeoutError) or (
                            isinstance(error, (OSError, http.client.HTTPException)) and time.monotonic() >= deadline
                        )
                    ):
                        reason = "timeout"
                    self.server.fail(reason)
                if not started:
                    status = 403 if self.server.free_only and self.server.infrastructure_failure else 502
                    self.send_error(status, "Provider response unverified.")
            finally:
                if watchdog is not None:
                    watchdog.cancel()

    @staticmethod
    def interrupt(connection):
        try:
            connection.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    def stream(self, response, request, deadline):
        limits = self.server.ledger.limits
        remaining, finished, usage = limits.output_bytes, False, None
        event = None
        while True:
            # A bounded line plus the socket inactivity timeout protects
            # against oversized and silent responses.
            if time.monotonic() >= deadline:
                raise TimeoutError("Provider exceeded the wall budget.")
            line = response.readline(remaining + 1)
            remaining -= len(line)
            if time.monotonic() >= deadline:
                raise TimeoutError("Provider exceeded the wall budget.")
            if not line or remaining < 0:
                break
            if line in (b"\n", b"\r\n"):
                if event is None:
                    continue
                if event == b"[DONE]":
                    if finished and usage is not None:
                        self.server.ledger.settle(request, usage)
                        self.wfile.write(b"data: [DONE]\n\n")
                        return
                    break
                frame = json.loads(event)
                choices = frame["choices"] if isinstance(frame, dict) and "choices" in frame else None
                if (not isinstance(choices, list) or len(choices) > 1
                        or frame.get("model") != self.server.model):
                    break
                if choices:
                    if finished or not isinstance(choices[0], dict) or choices[0].get("index") != 0:
                        break
                    delta = choices[0].get("delta", {})
                    tools = delta.get("tool_calls") if isinstance(delta, dict) else None
                    if tools is not None and (not isinstance(tools, list) or any(
                        not isinstance(tool, dict) or type(tool.get("index")) is not int
                        or not 0 <= tool["index"] < limits.tools_per_response for tool in tools
                    )):
                        break
                    reason = choices[0].get("finish_reason")
                    if reason not in (None, "stop", "tool_calls"):
                        break
                    finished = reason is not None
                if frame.get("usage") is not None:
                    counts = frame["usage"]
                    if not finished or usage is not None or not isinstance(counts, dict):
                        break
                    tokens_in, tokens_out = counts.get("prompt_tokens"), counts.get("completion_tokens")
                    if (type(tokens_in) is not int or not 0 <= tokens_in <= self.server.input_cap
                            or type(tokens_out) is not int or not 0 <= tokens_out <= self.server.output_cap):
                        break
                    if self.server.free_only and "cost" in counts and not is_zero(counts["cost"]):
                        break
                    usage = tokens_in + tokens_out
                self.wfile.write(b"data: " + event + b"\n\n")
                event = None
            elif line.startswith(b"data: ") and line.endswith(b"\n") and event is None:
                event = line[6:].rstrip(b"\r\n")
            elif line.startswith(b":") and event is None:
                continue
            else:
                break
        raise Refused("Missing valid terminal stream evidence.")
