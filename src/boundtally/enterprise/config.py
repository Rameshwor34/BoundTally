"""Validate a protected access file at startup and on each reload. Never log its contents."""

import hashlib
import os
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

import psycopg
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from pydantic import Field, model_validator

from boundtally.rpc import decode

from .model import Key, Schema

Role = Literal["gateway", "submitter", "viewer", "admin", "reviewer", "auditor", "reconciler"]
Hash = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Value = Annotated[str, Field(min_length=1, max_length=1024)]


def check_url(url, *, origin=False):
    parsed = urlsplit(url)
    local = origin and parsed.hostname in ("127.0.0.1", "localhost", "::1")
    if (
        not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or "\\" in url
        or "?" in url
        or "#" in url
        or any(ord(c) < 33 or ord(c) > 126 for c in url)
        or (parsed.scheme != "https" and not (local and parsed.scheme == "http"))
        or (origin and parsed.path)
        or parsed.port == 0
    ):
        raise ValueError("invalid service URL")
    return parsed.netloc


class Member(Schema):
    tenant: Key
    actor: Key
    role: Role
    disabled: bool = False
    expires: int | None = Field(default=None, gt=0)
    hashes: list[Hash] = Field(default_factory=list, max_length=8)
    subject: Value | None = None


class Provider(Schema):
    issuer: Value
    audience: Value
    public_key: str = Field(min_length=1, max_length=16384)

    @model_validator(mode="after")
    def valid_key(self):
        check_url(self.issuer)
        key = serialization.load_pem_public_key(self.public_key.encode())
        if not isinstance(key, RSAPublicKey) or key.key_size < 2048:
            raise ValueError("expected an RSA public key")
        return self


class Simulation(Schema):
    simulation: Literal[True]


class Adapter(Schema):
    url: Value
    batch_url: Value | None = None
    token: str = Field(min_length=1, max_length=8192, pattern=r"^[!-~]+$")

    @model_validator(mode="after")
    def valid_endpoint(self):
        check_url(self.url)
        if self.batch_url is not None:
            check_url(self.batch_url)
            if urlsplit(self.batch_url).netloc != urlsplit(self.url).netloc or self.batch_url == self.url:
                raise ValueError("batch endpoint needs a distinct path on the same adapter")
        return self


class Access(Schema):
    synthetic: bool = False
    dual_control: bool | None = None
    members: list[Member] = Field(min_length=1, max_length=10000)
    adapters: dict[Key, Simulation | Adapter] = Field(default_factory=dict)
    identity: Provider | None = None

    @model_validator(mode="after")
    def unambiguous(self):
        if not self.synthetic and self.dual_control is False:
            raise ValueError("dual policy control is required for external adapters")
        hashes = set()
        subjects = set()
        actors = set()
        for member in self.members:
            actor = (member.tenant, member.actor.casefold())
            if actor in actors:
                raise ValueError("duplicate actor")
            actors.add(actor)
            if member.subject is not None:
                subject = (member.tenant, member.subject)
                if subject in subjects or self.identity is None:
                    raise ValueError("duplicate or unconfigured subject")
                subjects.add(subject)
            elif not member.hashes and not member.disabled:
                raise ValueError("no credential")
            for token_hash in member.hashes:
                if token_hash in hashes or token_hash == hashlib.sha256(b"").hexdigest():
                    raise ValueError("duplicate or empty credential")
                hashes.add(token_hash)
        tenants = {m.tenant for m in self.members}
        for tenant, adapter in self.adapters.items():
            if self.synthetic != isinstance(adapter, Simulation) or tenant not in tenants:
                raise ValueError("adapter mismatch")
        return self


def read_config(path):
    limit = 4 * 1024 * 1024
    try:
        with Path(path).open("rb") as f:
            data = f.read(limit + 1)
        if len(data) > limit:
            raise ValueError("oversized configuration")
        return Access.model_validate(decode(data)).model_dump(exclude_none=True)
    except (OSError, ValueError, TypeError, RecursionError, UnsupportedAlgorithm):
        # Do not include validator context, adapter tokens or raw configuration lines.
        raise ValueError("invalid or unavailable access configuration") from None


def database_source():
    dsn = os.environ.get("BOUNDTALLY_DATABASE")
    dsn_path = os.environ.get("BOUNDTALLY_DATABASE_FILE")
    if bool(dsn) == bool(dsn_path):
        raise ValueError("provide exactly one database source")
    if dsn_path:
        try:
            dsn = Path(dsn_path).read_text(encoding="utf8").strip()
        except (OSError, ValueError):
            raise ValueError("database secret unavailable") from None
    if not dsn or not dsn.strip():
        raise ValueError("database connection string required")
    try:
        psycopg.conninfo.conninfo_to_dict(dsn)
    except psycopg.Error:
        raise ValueError("invalid database configuration") from None
    return dsn
