"""An MCP gateway: the agent talks to this process, and this process talks to the real tool server.

    agentshield gateway --policy policy.toml -- python my_server.py

It works on the stdio transport, one JSON message a line. Tools that the policy does not name are hidden and
refused. A refused call never reaches the server.
"""

from __future__ import annotations

import json
import queue
import subprocess
import sys
import threading
from typing import IO, Any

from .kernel import ToolCall
from .policy import Policy
from .rpc import decode, frames, request_object

MAX_LINE = 10_000_000
# Only the explicitly supported, trusted side-effect-free methods may bypass the effect policy.
PASS = {
    "initialize",
    "ping",
    "tools/list",
    "resources/list",
    "resources/templates/list",
    "resources/read",
    "resources/subscribe",
    "resources/unsubscribe",
    "prompts/list",
    "prompts/get",
    "completion/complete",
    "logging/setLevel",
    "notifications/initialized",
    "notifications/cancelled",
    "notifications/progress",
    "notifications/roots/list_changed",
}


class Gateway:
    def __init__(
        self,
        policy: Policy,
        command: list[str],
        client_in: IO[str] | None = None,
        client_out: IO[str] | None = None,
        timeout: float = 300,
    ):
        self.policy, self.timeout = policy, timeout
        self.client_in, self.client_out = client_in or sys.stdin, client_out or sys.stdout
        self.server = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8", bufsize=1
        )
        self._out, self._in = threading.Lock(), threading.Lock()
        self._waiting: dict[str, queue.Queue] = {}
        self._lists: set[str] = set()
        self._next = 0
        self._slots = threading.BoundedSemaphore(16)

    def _to_client(self, message: dict) -> None:
        with self._out:
            self.client_out.write(json.dumps(message, ensure_ascii=False) + "\n")
            self.client_out.flush()

    def _to_server(self, message: dict) -> None:
        with self._in:
            self.server.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
            self.server.stdin.flush()

    # --- server -> client ---------------------------------------------------------------------------------

    def _read_server(self) -> None:
        for line in frames(self.server.stdout, MAX_LINE):
            if line is None:
                continue
            try:
                message = decode(line)
            except (ValueError, RecursionError):
                continue  # not a protocol message
            if not isinstance(message, dict):
                continue
            answer = "method" not in message
            key = json.dumps(message.get("id"))
            if answer and (waiter := self._waiting.pop(key, None)) is not None:
                waiter.put(message)
                continue
            if answer and isinstance(message.get("id"), str) and message["id"].startswith("agentshield-"):
                continue  # came after the timeout
            if answer and key in self._lists:
                self._lists.discard(key)
                result = message.get("result")
                tools = result.get("tools") if isinstance(result, dict) else None
                if isinstance(tools, list):
                    message["result"]["tools"] = [
                        t
                        for t in tools
                        if isinstance(t, dict) and isinstance(t.get("name"), str) and t.get("name") in self.policy.tools
                    ]
            self._to_client(message)
        for waiter in list(self._waiting.values()):
            waiter.put(None)

    # --- client -> server ---------------------------------------------------------------------------------

    def request(self, method, params):
        with self._in:
            self._next += 1
            key = f"agentshield-{self._next}"
        box = queue.Queue()
        encoded = json.dumps(key)
        self._waiting[encoded] = box
        try:
            self._to_server({"jsonrpc": "2.0", "id": key, "method": method, "params": params})
            reply = box.get(timeout=self.timeout)
            if reply is None:
                raise ConnectionError("the tool server stopped")
            return reply
        finally:
            self._waiting.pop(encoded, None)

    def _call(self, message: dict) -> None:
        try:
            self._to_client(self.call(message))
        finally:
            self._slots.release()

    def call(self, message: dict) -> dict:
        def error(code, text):
            return {"jsonrpc": "2.0", "id": message["id"], "error": {"code": code, "message": text}}

        params = message.get("params")
        if not isinstance(params, dict):
            return error(-32602, "missing params")
        name, args = params.get("name"), params.get("arguments", {})
        if not isinstance(name, str) or not isinstance(args, dict):
            return error(-32602, "a tool call needs a name and an object of arguments")

        def run(**checked: Any) -> dict:
            return self.request("tools/call", {"name": name, "arguments": checked})

        d = self.policy.kernel.execute(ToolCall(name, args), run)
        if d.reason == "tool_error":
            return error(-32000, f"no answer from the tool: {d.detail}. It may have run.")
        if d.allowed:
            return {**d.result, "id": message["id"]}
        text = f"Refused by policy ({d.reason}). Do not retry this call or look for another way. Tell the user."
        return {
            "jsonrpc": "2.0",
            "id": message["id"],
            "result": {"content": [{"type": "text", "text": text}], "isError": True},
        }

    def handle(self, line: str) -> None:
        try:
            message = decode(line) if len(line) <= MAX_LINE else None
            if isinstance(message, dict):
                if "method" in message or not any(k in message for k in ("result", "error")):
                    try:
                        request_object(message)
                    except ValueError:
                        ident = message.get("id")
                        return self._to_client(
                            {
                                "jsonrpc": "2.0",
                                "id": ident if type(ident) in (str, int) else None,
                                "error": {"code": -32600, "message": "invalid request"},
                            }
                        )
                elif (
                    message.get("jsonrpc") != "2.0"
                    or type(message.get("id")) not in (str, int)
                    or set(message) not in ({"jsonrpc", "id", "result"}, {"jsonrpc", "id", "error"})
                ):
                    message = None
        except (ValueError, RecursionError):
            message = None
        if not isinstance(message, dict):  # also refuses batches, which could hide a call
            return self._to_client(
                {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "send one JSON object a line"}}
            )
        method = message.get("method")
        if isinstance(message.get("id"), str) and message["id"].startswith("agentshield-"):
            return self._to_client(
                {"jsonrpc": "2.0", "id": message["id"], "error": {"code": -32600, "message": "reserved request id"}}
            )
        if method == "tools/call":
            if message.get("id") is None:
                return None  # a call nobody waits for is dropped
            if not self._slots.acquire(blocking=False):
                return self._to_client(
                    {"jsonrpc": "2.0", "id": message["id"], "error": {"code": -32001, "message": "gateway busy"}}
                )
            threading.Thread(target=self._call, args=(message,), daemon=True).start()
            return None
        if method is not None and method not in PASS:
            if "id" not in message:
                return None
            return self._to_client(
                {"jsonrpc": "2.0", "id": message["id"], "error": {"code": -32601, "message": "unsupported method"}}
            )
        if method == "tools/list" and message.get("id") is not None:
            self._lists.add(json.dumps(message["id"]))
        return self._to_server(message)

    def serve(self) -> int:
        reader = threading.Thread(target=self._read_server, daemon=True)
        reader.start()
        try:
            for line in frames(self.client_in, MAX_LINE):
                if line is None or line.strip():
                    self.handle(line or "")
            for _ in range(16):
                self._slots.acquire()
        except BrokenPipeError:
            pass
        finally:
            try:
                self.server.stdin.close()
                self.server.wait(timeout=10)
            except (OSError, subprocess.TimeoutExpired):
                self.server.kill()
        return self.server.returncode or 0
