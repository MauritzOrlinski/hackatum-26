"""SQLite storage: one connection guarded by one re-entrant lock.

That is plenty for a demo and keeps every write strictly serial, which is
exactly what a matching engine wants.
"""
from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from typing import Iterator, List, Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS ngos (
    id            INTEGER PRIMARY KEY,
    name          TEXT NOT NULL,
    country       TEXT,
    website       TEXT,
    description   TEXT,
    status        TEXT NOT NULL DEFAULT 'pending',   -- pending | approved | rejected
    founded       INTEGER,                          -- year; track record for the rating
    annual_budget_cents INTEGER,                    -- yearly budget, to see how much co-funders cover
    created_at    TEXT NOT NULL
);

-- Other institutions that fund an NGO. The NGO rating is built from them (app/rating.py).
CREATE TABLE IF NOT EXISTS funders (
    id           INTEGER PRIMARY KEY,
    ngo_id       INTEGER NOT NULL REFERENCES ngos(id),
    name         TEXT NOT NULL,
    kind         TEXT NOT NULL DEFAULT 'company',   -- company | foundation | public
    annual_cents INTEGER NOT NULL,
    since        INTEGER,                           -- year the funding started
    created_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id     INTEGER PRIMARY KEY,
    handle TEXT NOT NULL UNIQUE,
    name   TEXT NOT NULL,
    role   TEXT NOT NULL CHECK (role IN ('employee', 'ngo', 'admin')),
    desk   TEXT,
    ngo_id INTEGER REFERENCES ngos(id)
);

CREATE TABLE IF NOT EXISTS projects (
    id                      INTEGER PRIMARY KEY,
    ngo_id                  INTEGER NOT NULL REFERENCES ngos(id),
    symbol                  TEXT NOT NULL UNIQUE,
    title                   TEXT NOT NULL,
    description             TEXT,
    category                TEXT NOT NULL,
    country                 TEXT NOT NULL,
    lat                     REAL,
    lon                     REAL,
    unit_name               TEXT NOT NULL,
    impact_metric           TEXT NOT NULL,
    impact_per_unit         REAL NOT NULL,             -- natural units, e.g. 300 people per borehole
    impact_score_per_unit   REAL,                      -- committee score; NULL until approved
    proposed_score_per_unit REAL,                      -- suggestion shown to the committee
    impact_source           TEXT NOT NULL DEFAULT 'reported',  -- satellite | reported | estimate
    approach                TEXT NOT NULL DEFAULT 'direct',    -- direct help | systems change
    solar_kwp               REAL,                      -- solar capacity the NGO reports for the site
    evidence_url            TEXT,
    status                  TEXT NOT NULL DEFAULT 'pending',   -- pending | listed | rejected
    submitted_by            INTEGER REFERENCES users(id),
    created_at              TEXT NOT NULL
);

-- Every impact measurement, newest last: committee scores, imports and solar checks.
CREATE TABLE IF NOT EXISTS measurements (
    id            INTEGER PRIMARY KEY,
    project_id    INTEGER NOT NULL REFERENCES projects(id),
    method        TEXT NOT NULL,                     -- score | solar
    impact_source TEXT NOT NULL,
    score_before  REAL,
    score_after   REAL,
    summary       TEXT NOT NULL,
    details       TEXT,                              -- JSON, e.g. the solar check and its site map
    created_by    INTEGER REFERENCES users(id),
    created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS asks (
    id               INTEGER PRIMARY KEY,
    project_id       INTEGER NOT NULL REFERENCES projects(id),
    unit_price_cents INTEGER NOT NULL CHECK (unit_price_cents > 0),
    quantity         REAL NOT NULL,
    total_cents      INTEGER NOT NULL,
    remaining_cents  INTEGER NOT NULL,
    status           TEXT NOT NULL DEFAULT 'pending',  -- pending | open | filled | cancelled
    seq              INTEGER NOT NULL DEFAULT 0,
    created_at       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS credits (
    id           INTEGER PRIMARY KEY,
    user_id      INTEGER NOT NULL REFERENCES users(id),
    source       TEXT NOT NULL CHECK (source IN ('profit_share', 'charity_day')),
    amount_cents INTEGER NOT NULL,
    memo         TEXT,
    created_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS orders (
    id                   INTEGER PRIMARY KEY,
    user_id              INTEGER NOT NULL REFERENCES users(id),
    source               TEXT NOT NULL,
    kind                 TEXT NOT NULL CHECK (kind IN ('direct', 'category')),
    project_id           INTEGER REFERENCES projects(id),
    category             TEXT NOT NULL,
    max_unit_price_cents INTEGER,
    max_impact_price     REAL,                 -- cents per impact point
    min_evidence         INTEGER,              -- 1 reported, 2 measured; NULL accepts any
    approach             TEXT,                 -- category orders: 'direct' or 'systems'
    amount_cents         INTEGER NOT NULL,
    filled_cents         INTEGER NOT NULL DEFAULT 0,
    cancelled_cents      INTEGER NOT NULL DEFAULT 0,
    status               TEXT NOT NULL DEFAULT 'open',   -- open | filled | cancelled
    basket_id            TEXT,
    anonymous            INTEGER NOT NULL DEFAULT 0,
    seq                  INTEGER NOT NULL,
    created_at           TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settlements (
    id          INTEGER PRIMARY KEY,
    total_cents INTEGER NOT NULL,
    created_by  INTEGER REFERENCES users(id),
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS fills (
    id               INTEGER PRIMARY KEY,
    order_id         INTEGER NOT NULL REFERENCES orders(id),
    ask_id           INTEGER NOT NULL REFERENCES asks(id),
    project_id       INTEGER NOT NULL REFERENCES projects(id),
    amount_cents     INTEGER NOT NULL,
    unit_price_cents INTEGER NOT NULL,
    settlement_id    INTEGER REFERENCES settlements(id),
    created_at       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS nominations (
    id         INTEGER PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id),
    ngo_name   TEXT NOT NULL,
    website    TEXT,
    category   TEXT,
    reason     TEXT,
    status     TEXT NOT NULL DEFAULT 'open',   -- open | invited | declined
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS nomination_votes (
    nomination_id INTEGER NOT NULL REFERENCES nominations(id),
    user_id       INTEGER NOT NULL REFERENCES users(id),
    PRIMARY KEY (nomination_id, user_id)
);

CREATE INDEX IF NOT EXISTS idx_asks_project ON asks(project_id, status);
CREATE INDEX IF NOT EXISTS idx_funders_ngo ON funders(ngo_id);
CREATE INDEX IF NOT EXISTS idx_measurements_project ON measurements(project_id);
CREATE INDEX IF NOT EXISTS idx_orders_open ON orders(status, category);
CREATE INDEX IF NOT EXISTS idx_orders_user ON orders(user_id);
CREATE INDEX IF NOT EXISTS idx_fills_project ON fills(project_id);
CREATE INDEX IF NOT EXISTS idx_fills_order ON fills(order_id);
"""


class Database:
    def __init__(self, path: str):
        self.conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.lock = threading.RLock()
        self._depth = 0

    def init_schema(self) -> None:
        with self.lock:
            self.conn.executescript(SCHEMA)
            self.conn.execute("INSERT OR IGNORE INTO meta (key, value) VALUES ('seq', 0)")

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        """A transaction. Nested calls join the outer transaction."""
        with self.lock:
            outer = self._depth == 0
            if outer:
                self.conn.execute("BEGIN IMMEDIATE")
            self._depth += 1
            try:
                yield self.conn
            except BaseException:
                self._depth -= 1
                if outer:
                    self.conn.execute("ROLLBACK")
                raise
            else:
                self._depth -= 1
                if outer:
                    self.conn.execute("COMMIT")

    def all(self, sql: str, args=()) -> List[dict]:
        with self.lock:
            return [dict(r) for r in self.conn.execute(sql, args).fetchall()]

    def one(self, sql: str, args=()) -> Optional[dict]:
        with self.lock:
            row = self.conn.execute(sql, args).fetchone()
            return dict(row) if row else None

    def value(self, sql: str, args=()):
        with self.lock:
            row = self.conn.execute(sql, args).fetchone()
            return row[0] if row else None

    def run(self, sql: str, args=()) -> int:
        with self.lock:
            return self.conn.execute(sql, args).lastrowid

    def next_seq(self) -> int:
        with self.lock:
            self.conn.execute("UPDATE meta SET value = value + 1 WHERE key = 'seq'")
            return self.conn.execute("SELECT value FROM meta WHERE key = 'seq'").fetchone()[0]
