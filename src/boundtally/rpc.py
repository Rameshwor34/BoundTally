"""Validation shared by the local stdio, compatibility HTTP and enterprise HTTP adapters."""

import json


def request_object(value, headers=None, strict=False):
    if not isinstance(value, dict) or value.get("jsonrpc") != "2.0":
        raise ValueError("expected one JSON-RPC 2.0 object")
    if "id" in value and type(value["id"]) not in (int, str):
        raise ValueError("invalid request id")
    method = value.get("method")
    params = value.get("params", {})
    if not isinstance(method, str) or not method or not isinstance(params, dict) or "result" in value or "error" in value:
        raise ValueError("invalid request")
    name = params.get("name")
    if method == "tools/call" and (
        not isinstance(name, str) or not name or not isinstance(params.get("arguments", {}), dict)
    ):
        raise ValueError("invalid tool arguments")
    if headers is not None:
        read = headers.getlist if hasattr(headers, "getlist") else lambda k: headers.get_all(k, [])
        for field, expected in (("Mcp-Method", method), ("Mcp-Name", name)):
            got = read(field)
            if (got or (strict and (field == "Mcp-Method" or method == "tools/call"))) and got != [expected]:
                raise ValueError("routing mismatch")
        if strict and (
            read("MCP-Protocol-Version") != ["2026-07-28"]
            or not isinstance(params.get("_meta"), dict)
            or params["_meta"].get("io.modelcontextprotocol/protocolVersion") != "2026-07-28"
        ):
            raise ValueError("missing or inconsistent protocol version")
    return value


def decode(raw):
    def distinct(pairs):
        result = {}
        for k, v in pairs:
            if k in result:
                raise ValueError("duplicate JSON key")
            result[k] = v
        return result

    def invalid(_):
        raise ValueError("invalid number")

    data = json.loads(raw, object_pairs_hook=distinct, parse_constant=invalid)
    json.dumps(data, allow_nan=False)
    return data


def frames(stream, limit):
    """Read bounded binary frames. An oversize line cannot turn into two requests."""
    source = getattr(stream, "buffer", stream)
    while True:
        line = source.readline(limit + 1)
        if not line:
            return
        newline = b"\n" if isinstance(line, bytes) else "\n"
        if len(line) > limit:
            while line and not line.endswith(newline):
                line = source.readline(limit + 1)
            yield None
            continue
        try:
            yield line.decode("utf8") if isinstance(line, bytes) else line
        except UnicodeError:
            yield None
