"""Loopback JSON POST adapter for a trusted stdio server and a separate operator console."""

import base64
import hmac
import html
import io
import json
import os
import queue
import re
import socket
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

from .gateway import Gateway
from .rpc import decode, request_object


def handler(gateway, token, reviewer=False):
    auth = "Basic " + base64.b64encode(("review:" + token).encode()).decode() if reviewer else "Bearer " + token
    ledger = gateway.policy.ledger

    class Handler(BaseHTTPRequestHandler):
        timeout = 15

        def send(self, status, body=None):
            web = isinstance(body, str)
            data = b"" if body is None else (body.encode() if web else json.dumps(body).encode())
            self.send_response(status)
            if reviewer and status == 401:
                self.send_header("WWW-Authenticate", 'Basic realm="Reviewer"')
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'; form-action 'self'")
            self.send_header("Content-Type", ("text/html" if web else "application/json") + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def allowed(self):
            expected = f"127.0.0.1:{self.server.server_port}"
            origins = self.headers.get_all("Origin", [])
            if self.headers.get_all("Host") != [expected] or (origins and origins != ["http://" + expected]):
                self.send(403)
            elif len(self.headers.get_all("Authorization", [])) != 1 or not hmac.compare_digest(
                self.headers["Authorization"].encode(), auth.encode()
            ):
                self.send(401)
            elif self.path != ("/" if reviewer else "/mcp"):
                self.send(404)
            else:
                return True
            return False

        def do_GET(self):
            if not self.allowed():
                return
            if not reviewer:
                return self.send(405)
            cards = []
            for q in ledger.pending():
                record = html.escape(q["record"])
                dim = html.escape(q["dimension"])
                cards.append(
                    f'<form method="post"><fieldset><legend>Is this record correct?</legend>'
                    f"<p><b>{record}</b> · {dim}</p>Projected extra loss {q['projected']:,} "
                    f"against budget {q['budget']:,}. Check the original record independently."
                    f'<input type="hidden" name="record" value="{record}">'
                    f'<input type="hidden" name="dimension" value="{dim}"><p>'
                    '<button name="answer" value="wrong">Wrong — charge in full</button> '
                    '<button name="answer" value="clear">Correct — clear record</button></p></fieldset></form>'
                )
            balances = "".join(
                f"<li>{html.escape(r['ledger'])} / {html.escape(r['dimension'])} "
                f"{r['exposure']:,} of {r['budget']:,} "
                f"{'OVER LIMIT' if r['exposure'] > r['budget'] else ''}</li>"
                for r in gateway.policy.open_lane.snapshots()
            )
            self.send(
                200,
                "<!doctype html><title>AgentShield review</title><h1>Record review</h1>"
                "<p>Answers affect the whole ledger. No action will be run automatically.</p>"
                + ("".join(cards) or "<p>No pending questions.</p>")
                + "<ul>"
                + balances
                + "</ul>",
            )

        def finish_refusal(self, length):
            # Closing with unread POST bytes can reset a Windows socket before
            # the client sees the refusal. Send first, then discard a bounded
            # body without parsing or waiting for another request.
            self.close_connection = True
            try:
                self.wfile.flush()
                self.connection.shutdown(socket.SHUT_WR)
                if length is not None and 0 < length <= 1_000_000:
                    self.connection.settimeout(0.2)
                    self.rfile.read1(length)
            except OSError:
                pass

        def do_POST(self):
            lengths = self.headers.get_all("Content-Length", [])
            size = None
            if (not self.headers.get_all("Transfer-Encoding") and len(lengths) == 1
                    and re.fullmatch(r"[0-9]{1,10}", lengths[0])):
                size = int(lengths[0])
            if not self.allowed():
                return self.finish_refusal(size)
            try:
                if size is None:
                    self.send(400)
                    return self.finish_refusal(None)
                if not 0 < size <= 1_000_000:
                    self.send(413)
                    return self.finish_refusal(None)
                raw = self.rfile.read(size)
                if len(raw) != size:
                    return self.send(400)
                if reviewer:
                    if (
                        not self.headers.get("Origin")
                        or self.headers.get_content_type() != "application/x-www-form-urlencoded"
                    ):
                        return self.send(403)
                    data = parse_qs(raw.decode(), strict_parsing=True, keep_blank_values=True, max_num_fields=3)
                    if set(data) != {"dimension", "record", "answer"} or any(len(v) != 1 for v in data.values()):
                        return self.send(400)
                    dim, key, answer = (data[k][0] for k in ("dimension", "record", "answer"))
                    if answer not in ("wrong", "clear") or not any(
                        (q["dimension"], q["record"]) == (dim, key) for q in ledger.pending()
                    ):
                        return self.send(400)
                    ledger.review(dim, key, wrong=answer == "wrong")
                    return self.do_GET()
                if self.headers.get_content_type() != "application/json":
                    return self.send(415)
                m=request_object(decode(raw),self.headers)
                method,params=m["method"],m.get("params",{})
                if method == "notifications/initialized" and "id" not in m:
                    gateway._to_server({"jsonrpc": "2.0", "method": method})
                    return self.send(202)
                if type(m.get("id")) not in (str, int):
                    return self.send(400)
                if method == "tools/call":
                    return self.send(200, gateway.call(m))
                if method not in ("initialize", "ping", "tools/list"):
                    return self.send(403)
                reply = gateway.request(method, params)
                if method == "tools/list" and "result" in reply:
                    result = reply["result"]
                    result["tools"] = [t for t in result["tools"] if t["name"] in gateway.policy.tools]
                self.send(200, {**reply, "id": m["id"]})
            except (ValueError, KeyError, TypeError, RecursionError, sqlite3.IntegrityError):
                self.send(400)
            except (OSError, queue.Empty):
                self.send(502)

    return Handler


def serve(policy, command, port):
    agent = os.environ.pop("AGENTSHIELD_TOKEN", "")
    owner = os.environ.pop("AGENTSHIELD_REVIEW_TOKEN", "")
    if min(len(agent), len(owner)) < 24 or agent == owner or not all(t.isascii() and t.isalnum() for t in (agent, owner)):
        raise ValueError("set distinct alphanumeric agent and reviewer tokens of at least 24 characters")
    address = "0.0.0.0" if os.environ.get("AGENTSHIELD_CONTAINER") == "1" else "127.0.0.1"
    gateway = Gateway(policy, command, client_out=io.StringIO())
    threading.Thread(target=gateway._read_server, daemon=True).start()
    try:
        with (
            ThreadingHTTPServer((address, port), handler(gateway, agent)) as api,
            ThreadingHTTPServer((address, port + 1), handler(gateway, owner, True)) as console,
        ):
            threading.Thread(target=console.serve_forever, daemon=True).start()
            print(f"Gateway http://127.0.0.1:{port}/mcp | Review http://127.0.0.1:{port + 1}/", flush=True)
            try:
                api.serve_forever()
            finally:
                console.shutdown()
    finally:
        gateway.server.kill()
        gateway.server.wait()
