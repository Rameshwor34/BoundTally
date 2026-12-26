"""Trusted single-writer edge. No persisted file is allowed to reactivate spending."""

import json
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

from .model import Fault, digest


def elapsed():
    if hasattr(time, "CLOCK_BOOTTIME"):
        return time.clock_gettime(time.CLOCK_BOOTTIME)
    return time.monotonic()


class Edge:
    def __init__(self):
        raise TypeError("use Edge.reserve or Edge.recover")

    @classmethod
    def reserve(cls, path, requests, issue):
        self = object.__new__(cls)
        self.path = Path(path)
        self.path.touch(mode=0o600, exist_ok=False)
        self.lock = threading.Lock()
        self.start = elapsed()
        self.wall = time.time()
        self.pid = os.getpid()
        requests = list(requests)
        self.batch = issue(requests)
        self.binding = digest(self.batch)
        if {r.operation: r.model_dump() for r in requests} != {k: v["request"] for k, v in self.batch["items"].items()}:
            raise Fault("allocation does not match the request")
        self.deadline = self.batch["expires"] - self.batch["issued"] - 1
        self.spent = set()
        self.sealed = False
        with self._db() as db:
            db.execute("CREATE TABLE batch (data TEXT NOT NULL,sealed INT NOT NULL)")
            db.execute("INSERT INTO batch VALUES (?,0)", (json.dumps(self.batch),))
            db.execute("CREATE TABLE entries(seq INTEGER PRIMARY KEY,operation TEXT UNIQUE,status TEXT)")
            db.execute("CREATE TABLE deferred(operation TEXT PRIMARY KEY,reason TEXT)")
        return self

    @contextmanager
    def _db(self):
        db = sqlite3.connect(self.path.resolve().as_uri() + "?mode=rw", uri=True, timeout=5)
        db.execute("PRAGMA synchronous=FULL")
        try:
            with db:
                yield db
        finally:
            db.close()

    @classmethod
    def recover(cls, path):
        """An unclean restart burns all remaining rights as unresolved until operator reconciliation."""
        self = object.__new__(cls)
        self.path = Path(path)
        self.lock = threading.Lock()
        self.sealed = True
        self.pid = os.getpid()
        self.spent = set()
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            data, sealed = db.execute("SELECT data,sealed FROM batch").fetchone()
            self.batch = json.loads(data)
            self.binding = digest(self.batch)
            if not sealed:
                for key in self.batch["items"]:
                    db.execute("INSERT OR IGNORE INTO entries(operation,status) VALUES (?,'unknown')", (key,))
                db.execute("UPDATE batch SET sealed=1")
        return self

    def _valid(self):
        if self.sealed or os.getpid() != self.pid:
            return False
        age = elapsed() - self.start
        wall_age = time.time() - self.wall
        if not (0 <= age < self.deadline and 0 <= wall_age < self.deadline and abs(age - wall_age) < 1):
            self.sealed = True
            return False
        return True

    def execute(self, req, dispatch):
        with self.lock:
            key = req.operation
            item = self.batch["items"].get(key)
            reason = None
            if not self._valid():
                reason = "offline authority ended"
            elif not item or item["request"] != req.model_dump():
                reason = "not preallocated"
            with self._db() as db:
                db.execute("BEGIN IMMEDIATE")
                data, sealed = db.execute("SELECT data,sealed FROM batch").fetchone()
                keys = {row[0] for row in db.execute("SELECT operation FROM entries")}
                if (
                    sealed
                    or digest(json.loads(data)) != self.binding
                    or digest(self.batch) != self.binding
                    or keys != self.spent
                ):
                    self.sealed = True
                    raise Fault("sealed or changed offline state")
                if key in keys:
                    raise Fault("already debited")
                if reason:
                    db.execute("INSERT OR IGNORE INTO deferred VALUES (?,?)", (key, reason))
                else:
                    db.execute("INSERT INTO entries(operation,status) VALUES (?,'unknown')", (key,))
            if reason:
                raise Fault(reason)
            self.spent.add(key)
            if not self._valid():
                raise Fault("deadline crossed, reconcile before retry")
            try:
                ok = dispatch(req) is True
            except Exception:
                ok = False
            if ok:
                with self._db() as db:
                    db.execute("UPDATE entries SET status='confirmed' WHERE operation=?", (key,))
            return "confirmed" if ok else "unknown"

    def status(self):
        with self.lock, self._db() as db:
            debited = {r[0] for r in db.execute("SELECT operation FROM entries")}
            data, sealed = db.execute("SELECT data,sealed FROM batch").fetchone()
            valid = (
                self._valid()
                and not sealed
                and digest(json.loads(data)) == self.binding == digest(self.batch)
                and debited == self.spent
            )
            return dict(
                grant=self.batch["id"],
                expires=self.batch["expires"],
                usable=bool(valid),
                remaining={
                    d: sum(
                        v["amount"]
                        for k, v in self.batch["items"].items()
                        if k not in debited and v["dimension"] == d and valid
                    )
                    for d in ("money_cents", "records")
                },
                deferred=db.execute("SELECT * FROM deferred").fetchall(),
            )

    def settle(self, send):
        with self.lock:
            if os.getpid() != self.pid:
                raise Fault("gateway process changed")
            self.sealed = True
            with self._db() as db:
                db.execute("BEGIN IMMEDIATE")
                data, sealed = db.execute("SELECT data,sealed FROM batch").fetchone()
                rows = db.execute("SELECT * FROM entries ORDER BY seq").fetchall()
                if (
                    digest(json.loads(data)) != self.binding
                    or digest(self.batch) != self.binding
                    or (not sealed and {r[1] for r in rows} != self.spent)
                ):
                    raise Fault("changed local state, recover conservatively")
                db.execute("UPDATE batch SET sealed=1")
            entries = [dict(seq=i, operation=k, status=v) for i, k, v in rows]
            receipt = send(self.batch["id"], entries)
            if receipt != digest(entries):
                raise Fault("receipt mismatch")
            return receipt


class Remote:
    """Use a gateway credential kept outside the agent. The agent never supplies an allocation."""

    def __init__(self, url, credential):
        import httpx

        parsed = urlsplit(url)
        if (
            not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
            or parsed.path not in ("", "/")
            or any(c.isspace() for c in url)
            or (
                parsed.scheme != "https"
                and not (parsed.scheme == "http" and parsed.hostname == "127.0.0.1" and parsed.port)
            )
        ):
            raise ValueError("HTTPS service origin required")
        self.client = httpx.Client(
            base_url=url, headers={"Authorization": "Bearer " + credential}, timeout=10, trust_env=False
        )

    def close(self):
        self.client.close()

    def reserve(self, path, requests):
        def issue(items):
            return self.client.post("/api/allocate", json=[r.model_dump() for r in items]).raise_for_status().json()

        return Edge.reserve(path, requests, issue)

    def sync(self, edge):
        def send(grant, entries):
            return self.client.post("/api/settle", json={"grant": grant, "entries": entries}).raise_for_status().json()

        return edge.settle(send)
