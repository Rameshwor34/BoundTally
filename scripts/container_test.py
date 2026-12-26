"""Exercise the demo in a disposable Compose project."""

import base64
import http.client
import json
import os
import secrets
import subprocess
import time

agent, owner = secrets.token_hex(24), secrets.token_hex(24)
env = dict(os.environ, AGENTSHIELD_TOKEN=agent, AGENTSHIELD_REVIEW_TOKEN=owner)
project = "agentshield-check-" + secrets.token_hex(4)


def compose(*args):
    subprocess.run(["docker", "compose", "-p", project, *args], check=True, env=env)


def api(method, params):
    conn = http.client.HTTPConnection("127.0.0.1", 8787, timeout=8)
    message = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    conn.request(
        "POST", "/mcp", json.dumps(message), {"Authorization": "Bearer " + agent, "Content-Type": "application/json"}
    )
    reply = conn.getresponse()
    assert reply.status == 200, reply.status
    return json.load(reply)["result"]


try:
    compose("up", "-d", "--build")
    for _ in range(20):
        try:
            listing = api("tools/list", {})
            break
        except OSError:
            time.sleep(0.5)
    else:
        raise RuntimeError("demo did not start")
    assert listing["tools"][0]["name"] == "pay_invoice"
    args = {"name": "pay_invoice", "arguments": {"account": "ACC-1001", "invoice": "INV-1", "amount_cents": 1250000}}
    assert "Simulated only" in api("tools/call", args)["content"][0]["text"]
    args["arguments"]["amount_cents"] = 2000000
    assert "review_pending" in api("tools/call", args)["content"][0]["text"]
    conn = http.client.HTTPConnection("127.0.0.1", 8788, timeout=8)
    conn.request(
        "GET", "/", headers={"Authorization": "Basic " + base64.b64encode(("review:" + owner).encode()).decode()}
    )
    assert b"ACC-1001" in conn.getresponse().read()
    print("Container demo passed")
finally:
    compose("down", "-v")
