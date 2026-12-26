"""A robust ledger in SQLite: shared by many processes, and still correct after a crash.

Check-and-reserve runs in one write transaction, so two gateways cannot spend the same budget. A process
that dies between reserve and commit leaves its charge in place: it is counted, never forgotten.
"""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path

from .effects import Charge
from .ledger import Overdraw, ReviewNeeded, checked_exposure

SCHEMA = """
CREATE TABLE IF NOT EXISTS questions (dimension TEXT, cls TEXT, projected INTEGER, budget INTEGER,
    PRIMARY KEY(dimension, cls));
CREATE TABLE IF NOT EXISTS reviews (dimension TEXT, cls TEXT, wrong INTEGER NOT NULL,
    PRIMARY KEY(dimension, cls));
CREATE TABLE IF NOT EXISTS holds (id INTEGER PRIMARY KEY, at REAL NOT NULL, state TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS charges (hold INTEGER NOT NULL REFERENCES holds(id), ledger TEXT NOT NULL,
    dimension TEXT NOT NULL, cls TEXT NOT NULL, nominal INTEGER NOT NULL, deviation INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS claims (key TEXT PRIMARY KEY, hold INTEGER NOT NULL REFERENCES holds(id));
CREATE INDEX IF NOT EXISTS charges_by_ledger ON charges (ledger, dimension);
CREATE INDEX IF NOT EXISTS charges_by_hold ON charges (hold);
"""


class AlreadyClaimed(Exception):
    """This piece of evidence has already backed another effect."""


class SqliteLedger:
    """Same rules and methods as RobustLedger. `window` in seconds makes the budget a rolling one."""

    def __init__(
        self,
        path: str | Path,
        name: str,
        budgets: Mapping[str, int],
        gamma: int | None = 0,
        parent: SqliteLedger | None = None,
        window: float | None = None,
        clock: Callable[[], float] = time.time,
        *,
        rho: int = 0,
        extra: SqliteLedger | None = None,
        ask: bool = False,
        source: str | None = None,
    ):
        self.ask = ask
        self.source = source or name
        self.extra = extra
        self.rho = parent.rho if parent else rho
        checked_exposure(0, {}, gamma, {}, self.rho)
        if extra and (Path(extra.path) != Path(path) or extra.parent or extra.extra):
            raise ValueError("extra cap must be a single ledger in the same database")
        if extra and extra.source != extra.name and extra.source != name:
            raise ValueError("a cap view must cover this ledger")
        if self.source != name and (parent or extra):
            raise ValueError("a cap view cannot own other ledgers")
        if parent is not None and parent.source != parent.name:
            raise ValueError("a cap view cannot be a parent")
        if any(isinstance(b, bool) or not isinstance(b, int) or not 0 <= b < 2**62 for b in budgets.values()):
            raise ValueError("budgets must be non-negative integers")
        if parent and Path(parent.path) != Path(path):
            raise ValueError("a parent must live in the same file")
        self.path, self.name, self.budgets, self.gamma = str(path), name, dict(budgets), gamma
        self.parent, self.window, self.clock = parent, window, clock
        with self._open() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)

    def _open(self) -> _Connection:
        return _Connection(self.path)

    def _path(self) -> list[SqliteLedger]:
        node, path = self, []
        while node is not None:
            path.append(node)
            if node.extra:
                path.append(node.extra)
            node = node.parent
        return path

    def review(self, dimension: str, cls: str, *, wrong: bool) -> None:
        if type(wrong) is not bool or dimension not in self.budgets or not cls:
            raise ValueError("invalid review")
        with self._open() as db:
            db.execute("INSERT INTO reviews VALUES (?, ?, ?)", (dimension, cls, wrong))

    def pending(self) -> list[dict]:
        with self._open() as db:
            return [
                dict(dimension=d, record=c, projected=v, budget=b)
                for d, c, v, b in db.execute(
                    "SELECT q.* FROM questions q LEFT JOIN reviews r USING(dimension, cls) WHERE r.cls IS NULL"
                )
            ]

    def _question(self, db, charges, now):
        for c in charges:
            snapshot = self._snapshot(db, c.dimension, now)
            data = snapshot["inputs"]
            key = (c.dimension, c.cls)
            if c.cls in data["findings"]:
                continue
            if db.execute("SELECT 1 FROM questions WHERE dimension=? AND cls=?", key).fetchone():
                raise ReviewNeeded(c.cls)
            projected = data["deviations"].get(c.cls, 0) + sum(
                x.deviation for x in charges if (x.dimension, x.cls) == key
            )
            if projected * 5 > snapshot["budget"] and db.execute("SELECT COUNT(*) FROM questions").fetchone()[0] < 3:
                db.execute("INSERT INTO questions VALUES (?,?,?,?)", (*key, projected, snapshot["budget"]))
                db.commit()  # persist the question only, before creating a hold or consuming evidence
                raise ReviewNeeded(c.cls)

    def _snapshot(self, db: sqlite3.Connection, dimension: str, now: float) -> dict:
        since = float("-inf") if self.window is None else now - self.window
        rows = db.execute(
            "SELECT c.cls, SUM(c.nominal), SUM(c.deviation) FROM charges c JOIN holds h ON h.id = c.hold "
            "WHERE c.ledger = ? AND c.dimension = ? AND h.state != 'cancelled' AND h.at > ? GROUP BY c.cls",
            (self.source, dimension, since),
        ).fetchall()
        findings = {k: bool(v) for k, v in db.execute("SELECT cls, wrong FROM reviews WHERE dimension=?", (dimension,))}
        inputs = dict(
            nominal=sum(r[1] for r in rows),
            deviations={r[0]: r[2] for r in rows},
            gamma=self.gamma,
            findings=findings,
            rho=self.rho,
        )
        return dict(
            ledger=self.name,
            dimension=dimension,
            budget=self.budgets.get(dimension, 0),
            inputs=inputs,
            exposure=checked_exposure(**inputs),
        )

    def _exposure(self, db: sqlite3.Connection, dimension: str, now: float | None = None) -> int:
        return self._snapshot(db, dimension, self.clock() if now is None else now)["exposure"]

    def snapshots(self) -> list[dict]:
        with self._open() as db:
            db.execute("BEGIN")
            now = self.clock()
            return [node._snapshot(db, d, now) for node in self._path() for d in node.budgets]

    def exposure(self, dimension: str) -> int:
        with self._open() as db:
            return self._exposure(db, dimension)

    def reserve(self, charges: Iterable[Charge], claim: str | None = None) -> int:
        """`claim` names the evidence behind this effect. Each claim can be used once, ever."""
        if self.source != self.name:
            raise ValueError("a cap view cannot reserve independently")
        charges = tuple(charges)
        with self._open() as db:
            db.execute("BEGIN IMMEDIATE")  # one writer at a time, across processes
            now = self.clock()
            path = self._path()
            for node in path:
                if node.ask:
                    node._question(db, charges, now)
            rid = db.execute("INSERT INTO holds (at, state) VALUES (?, 'open')", (now,)).lastrowid
            if claim is not None:
                try:
                    db.execute("INSERT INTO claims VALUES (?, ?)", (claim, rid))
                except sqlite3.IntegrityError:
                    raise AlreadyClaimed(claim) from None
            for node in path:
                if node.source != node.name:
                    continue
                db.executemany(
                    "INSERT INTO charges VALUES (?, ?, ?, ?, ?, ?)",
                    [(rid, node.name, c.dimension, c.cls, c.nominal, c.deviation) for c in charges],
                )
            for node in path:
                for dim in {c.dimension for c in charges}:
                    exposure, budget = node._exposure(db, dim, now), node.budgets.get(dim, 0)
                    if exposure > budget:
                        raise Overdraw(node.name, dim, exposure, budget)  # leaving the block rolls back
            return rid

    def _finish(self, rid: int, state: str) -> None:
        with self._open() as db:
            if db.execute("UPDATE holds SET state = ? WHERE id = ? AND state = 'open'", (state, rid)).rowcount != 1:
                raise KeyError(rid)
            if state == "cancelled":
                db.execute("DELETE FROM claims WHERE hold = ?", (rid,))

    def commit(self, rid: int) -> None:
        self._finish(rid, "committed")

    def cancel(self, rid: int) -> None:
        self._finish(rid, "cancelled")


class _Connection:
    """One short connection per operation: commits on success, rolls back on any error, always closes."""

    def __init__(self, path: str):
        self.path = path

    def __enter__(self) -> sqlite3.Connection:
        self.db = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        return self.db

    def __exit__(self, kind, *rest) -> None:
        try:
            if self.db.in_transaction:
                self.db.execute("ROLLBACK" if kind else "COMMIT")
        finally:
            self.db.close()


class EvidenceLane:
    """Pays from the whole budget with unused evidence, and from the open share without it."""

    def __init__(self, whole: SqliteLedger, rest: SqliteLedger, claim: str | None):
        self.whole, self.rest, self.claim = whole, rest, claim

    def reserve(self, charges: Iterable[Charge]) -> int:
        charges = tuple(charges)
        if self.claim is not None:
            try:
                return self.whole.reserve(charges, self.claim)
            except AlreadyClaimed:
                pass
        return self.rest.reserve(charges)

    def commit(self, rid: int) -> None:
        self.whole.commit(rid)  # both lanes share one table of holds

    def cancel(self, rid: int) -> None:
        self.whole.cancel(rid)
