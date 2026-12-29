"""ASGI control plane. Designed for a trusted TLS ingress with a fixed public origin."""

import argparse
import asyncio
import hashlib
import json
import os
import secrets
import threading
import time
from collections import Counter
from pathlib import Path

import httpx
import jwt
import psycopg
import uvicorn
from fastapi import FastAPI
from fastapi import Request as WebRequest
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import Field, ValidationError

from boundtally.rpc import decode, request_object

from .authority import Authority, Identity
from .config import check_url, database_source, read_config
from .model import Amount, Fault, Key, Request, Rules, Schema

UI = Path(__file__).with_name("ui")


class Answer(Schema):
    key: str = Field(min_length=1, max_length=100)
    seq: int
    wrong: bool
    basis: Key
    checkpoint: str = Field(pattern=r"^[0-9a-f]{64}$")


class Outcome(Schema):
    operation: Key
    occurred: bool
    reference: Key


class PolicyPreview(Schema):
    revision: Amount
    rules: Rules | None = None
    suspended: bool | None = None


class PolicyUpdate(PolicyPreview):
    checkpoint: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


class PolicyProposal(PolicyPreview):
    checkpoint: str = Field(pattern=r"^[0-9a-f]{64}$")


class PolicyDecision(Schema):
    proposal: str = Field(pattern=r"^[0-9a-f]{32}$")
    checkpoint: str = Field(pattern=r"^[0-9a-f]{64}$")
    approve: bool


def dual_control(cfg):
    # Existing synthetic-only labs may retain their one-admin workflow.
    return not cfg.get("synthetic", False) or cfg.get("dual_control") is True


def administrators(request):
    """The immutable access-file snapshot used to authenticate this request."""
    return {
        m["actor"]: m.get("expires")
        for m in request.state.cfg["members"]
        if m["tenant"] == request.state.who.tenant and m["role"] == "admin" and not m.get("disabled")
    }


class Entry(Schema):
    seq: Amount
    operation: Key
    status: str


class Settlement(Schema):
    grant: Key
    entries: list[Entry] = Field(max_length=100)


def authenticate(value, config):
    if not value.startswith("Bearer ") or len(value) > 8192:
        raise Fault("credential required", 401)
    token = value[7:]
    if not token or not token.isascii() or any(ord(c) < 33 or ord(c) > 126 for c in token):
        raise Fault("credential required", 401)
    key = hashlib.sha256(token.encode()).hexdigest()
    for record in config["members"]:
        if record.get("disabled") or record.get("expires", float("inf")) <= time.time():
            continue
        if any(secrets.compare_digest(key, h) for h in record.get("hashes", [])):
            return Identity(record["tenant"], record["actor"], record["role"])
    if oidc := config.get("identity"):
        try:
            claims = jwt.decode(
                token,
                oidc["public_key"],
                algorithms=["RS256"],
                issuer=oidc["issuer"],
                audience=oidc["audience"],
                options={"require": ["iat", "exp", "sub", "aud", "iss"]},
            )
        except (jwt.PyJWTError, TypeError, ValueError, OverflowError):
            raise Fault("invalid access token", 401) from None
        for m in config["members"]:
            if (
                m.get("subject") == claims["sub"]
                and m["tenant"] == claims.get("organization")
                and not m.get("disabled")
                and m.get("expires", float("inf")) > time.time()
            ):
                return Identity(m["tenant"], m["actor"], m["role"])
    raise Fault("invalid credential", 401)


def connector(cfg, who, *, batch=False):
    """The tenant's trusted adapter must durably deduplicate operation and reference."""
    endpoint = cfg.get("adapters", {}).get(who.tenant)
    if not endpoint:
        raise Fault("adapter not configured", 503)
    if endpoint.get("simulation") is True and cfg.get("synthetic") is True:
        if batch:
            return lambda batch_id, requests: {r.operation: True for r in requests}
        return lambda req: True
    url = endpoint.get("batch_url" if batch else "url")
    if not url:
        raise Fault("adapter does not support batch dispatch", 503)
    if not url.startswith("https://"):
        raise Fault("HTTPS required", 503)

    def post(key, payload):
        with (
            httpx.Client(timeout=8, trust_env=False, follow_redirects=False) as client,
            client.stream(
                "POST",
                url,
                json=payload,
                headers={"Authorization": "Bearer " + endpoint["token"], "Idempotency-Key": key},
            ) as resp,
        ):
            if resp.status_code != 200:
                return False
            buf = bytearray()
            for chunk in resp.iter_bytes(8192):
                buf.extend(chunk)
                if len(buf) > 65536:
                    return False
            result = decode(buf)
            return result if type(result) is dict else {}

    def call(req):
        result = post(req.operation, req.model_dump())
        return bool(result) and result.get("confirmed") is True and result.get("operation") == req.operation

    if batch:

        def group(batch_id, requests):
            data = dict(batch=batch_id, requests=[r.model_dump() for r in requests])
            result = post(batch_id, data)
            if not result or result.get("batch") != batch_id:
                return None
            return result.get("confirmed")

        return group

    return call


def error(status, reason):
    return JSONResponse({"error": reason}, status_code=status, headers={"Cache-Control": "no-store"})


def create_app(authority, config_path, origin):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    lock = threading.Lock()
    inflight = Counter()
    stats = {}
    host = check_url(origin, origin=True)

    @app.exception_handler(RequestValidationError)
    async def invalid(req, exc):
        return error(422, "invalid request fields")

    @app.exception_handler(Fault)
    async def refused(req, exc):
        return error(exc.code, str(exc))

    @app.exception_handler(psycopg.Error)
    async def database(req, exc):
        return error(503, "authority unavailable, check operation status")

    @app.middleware("http")
    async def boundary(request, call_next):
        headers = request.headers
        if headers.getlist("host") != [host] or headers.getlist("origin") not in ([], [origin]):
            return error(403, "unrecognized origin")
        protected = request.url.path not in ("/", "/console.js", "/console.css", "/health")
        tenant = None
        start = time.monotonic()
        if protected:
            try:
                cfg = await asyncio.to_thread(read_config, config_path)
                auth = headers.getlist("authorization")
                who = authenticate(auth[0] if len(auth) == 1 else "", cfg)
                request.state.who = who
                request.state.cfg = cfg
            except Fault as exc:
                return error(exc.code, str(exc))
            except (ValueError, KeyError, OSError):
                return error(503, "configuration unavailable")
            if request.method == "POST":
                media = headers.getlist("content-type")
                if (
                    len(media) != 1
                    or media[0].split(";")[0].strip().lower() != "application/json"
                    or "content-encoding" in headers
                ):
                    return error(415, "JSON required")
                lengths = headers.getlist("content-length")
                if "transfer-encoding" in headers or len(lengths) != 1 or not lengths[0].isdigit() or len(lengths[0]) > 7:
                    return error(400, "fixed content length required")
                if not 0 < int(lengths[0]) <= 524288:
                    return error(413, "message too large")
            tenant = who.tenant
            with lock:
                if inflight[tenant] >= 8:
                    return error(429, "organization busy")
                inflight[tenant] += 1
        try:
            if protected and request.method == "POST":
                try:
                    raw = await asyncio.wait_for(request.body(), 10)
                    if len(raw) != int(lengths[0]) or len(raw) > 524288:
                        return error(413, "message too large")
                    request.state.payload = decode(raw)
                except (ValueError, RecursionError, TimeoutError):
                    return error(400, "invalid JSON body")
            response = await call_next(request)
            response.headers.update(
                {
                    "Cache-Control": "no-store",
                    "X-Content-Type-Options": "nosniff",
                    "Referrer-Policy": "no-referrer",
                    "Content-Security-Policy": "default-src 'self'; object-src 'none'; "
                    "frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
                }
            )
            return response
        finally:
            if tenant:
                with lock:
                    inflight[tenant] -= 1
                    sample = stats.setdefault(tenant, Counter())
                    sample["requests"] += 1
                    sample["elapsed_ms"] += round((time.monotonic() - start) * 1000)

    @app.get("/")
    def home():
        return FileResponse(UI / "index.html")

    @app.get("/console.js")
    def js():
        return FileResponse(UI / "console.js", media_type="text/javascript")

    @app.get("/console.css")
    def css():
        return FileResponse(UI / "console.css", media_type="text/css")

    @app.get("/health")
    def health():
        return {"alive": True}

    @app.get("/api/ready")
    def ready(request: WebRequest):
        who = request.state.who
        who.require("admin", "viewer", "auditor", "reviewer", "reconciler", "gateway", "submitter")
        with authority.db(who, consistent=True) as db:
            snapshot, _ = authority._read(db, who)
        return {"ready": True, "suspended": snapshot["suspended"]}

    @app.get("/api/state")
    def state(request: WebRequest):
        who = request.state.who
        if who.role == "admin":
            result = authority.snapshot(who, admins=administrators(request))
        else:
            result = authority.snapshot(who)
        result["dual_control"] = dual_control(request.state.cfg)
        result["synthetic"] = request.state.cfg.get("synthetic", False)
        with lock:
            result["metrics"] = dict(stats.get(who.tenant, {}))
        return result

    @app.get("/api/export")
    def export(request: WebRequest):
        return authority.export(request.state.who)

    @app.post("/api/review")
    def review(request: WebRequest, body: Answer):
        return authority.review(request.state.who, **body.model_dump())

    @app.post("/api/reconcile")
    def reconcile(request: WebRequest, body: Outcome):
        return authority.reconcile(request.state.who, body.operation, body.occurred, body.reference)

    @app.post("/api/policy/preview")
    def preview(request: WebRequest, body: PolicyPreview):
        preview = authority.preview_policy(request.state.who, body.revision, body.rules, body.suspended)
        # Display exactly the defaults which would be committed. The journal
        # and the internal preview remain free of raw catalog records.
        if body.rules is not None:
            preview["effective_rules"] = body.rules.model_dump()
        return preview

    @app.post("/api/policy")
    def policy(request: WebRequest, body: PolicyUpdate):
        if body.rules is None and body.suspended is None:
            raise Fault("policy update is empty", 422)
        return authority.activate(
            request.state.who,
            body.revision,
            body.rules,
            body.suspended,
            body.checkpoint,
            single_admin=not dual_control(request.state.cfg),
        )

    @app.post("/api/policy/propose")
    def propose(request: WebRequest, body: PolicyProposal):
        if not dual_control(request.state.cfg):
            raise Fault("dual control is disabled for this simulation", 403)
        return authority.propose_policy(
            request.state.who,
            administrators(request),
            revision=body.revision,
            rules=body.rules,
            suspended=body.suspended,
            checkpoint=body.checkpoint,
        )

    @app.post("/api/policy/decision")
    def decide(request: WebRequest, body: PolicyDecision):
        if not dual_control(request.state.cfg):
            raise Fault("dual control is disabled for this simulation", 403)
        return authority.decide_policy(request.state.who, administrators(request), **body.model_dump())

    @app.post("/api/allocate")
    def allocate(request: WebRequest, body: list[Request]):
        return authority.allocate(request.state.who, body)

    @app.post("/api/settle")
    def settle(request: WebRequest, body: Settlement):
        return authority.sync(request.state.who, body.grant, [r.model_dump() for r in body.entries])

    @app.post("/api/execute")
    def execute(request: WebRequest, body: Request):
        who = request.state.who
        who.require("gateway", "submitter")
        return authority.execute(who, body, connector(request.state.cfg, who))

    @app.post("/api/execute/batch")
    def execute_batch(request: WebRequest, body: list[Request]):
        who = request.state.who
        who.require("gateway", "submitter")
        return authority.execute_batch(who, body, connector(request.state.cfg, who, batch=True))

    @app.post("/mcp")
    def rpc(request: WebRequest):
        who = request.state.who
        who.require("gateway", "submitter")
        try:
            m = request_object(request.state.payload, request.headers, strict=True)
            if "id" not in m:
                raise ValueError
            if m["method"] == "tools/list":
                result = {
                    "tools": [
                        {
                            "name": "submit_effect",
                            "description": "Submit a cataloged operation",
                            "inputSchema": Request.model_json_schema(),
                        }
                    ]
                }
            elif m["method"] == "tools/call" and m["params"]["name"] == "submit_effect":
                req = Request.model_validate(m["params"]["arguments"])
                outcome = authority.execute(who, req, connector(request.state.cfg, who))
                result = {
                    "content": [{"type": "text", "text": json.dumps(outcome)}],
                    "isError": outcome["status"] != "confirmed",
                }
            else:
                raise ValueError
        except (ValidationError, ValueError, KeyError) as exc:
            if isinstance(exc, Fault):
                raise
            return error(400, "invalid MCP request or routing headers")
        return {"jsonrpc": "2.0", "id": m["id"], "result": result}

    return app


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--port", type=int, default=8789)
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--origin", default=os.environ.get("BOUNDTALLY_ORIGIN"))
    parser.add_argument("--pool-size", type=int, choices=range(1, 65), metavar="N", default=12)
    parser.add_argument(
        "--check-config", action="store_true", help="Validate configuration and quit without database access"
    )
    args = parser.parse_args()
    origin = args.origin or f"http://127.0.0.1:{args.port}"
    try:
        check_url(origin, origin=True)
        cfg = read_config(args.config)
    except ValueError as exc:
        parser.error(str(exc))
    if args.check_config:
        print(f"Valid access configuration for {len(cfg['members'])} memberships")
        return
    try:
        dsn = database_source()
    except ValueError as exc:
        parser.error(str(exc))
    with Authority.pooled(dsn, args.pool_size) as authority:
        app = create_app(authority, args.config, origin)
        uvicorn.run(
            app,
            host=args.bind,
            port=args.port,
            access_log=False,
            limit_concurrency=64,
            timeout_graceful_shutdown=30,
            proxy_headers=False,
        )


if __name__ == "__main__":
    main()
