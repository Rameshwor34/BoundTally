"""Pretend stdio tool. Only echoes calls. No real payments."""

import json
import sys

for line in sys.stdin:
    m = json.loads(line)
    if "id" not in m:
        continue
    method = m["method"]
    if method == "initialize":
        result = {
            "protocolVersion": m["params"]["protocolVersion"],
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "pretend-bank", "version": "1"},
        }
    elif method == "tools/list":
        fields = {"invoice": {"type": "string"}, "account": {"type": "string"}, "amount_cents": {"type": "integer"}}
        result = {
            "tools": [
                {
                    "name": "pay_invoice",
                    "description": "Simulate paying an invoice",
                    "inputSchema": {"type": "object", "properties": fields, "required": list(fields)},
                }
            ]
        }
    elif method == "tools/call":
        result = {"content": [{"type": "text", "text": "Simulated only: " + json.dumps(m["params"])}]}
    else:
        result = {}
    print(json.dumps({"id": m["id"], "jsonrpc": "2.0", "result": result}), flush=True)
