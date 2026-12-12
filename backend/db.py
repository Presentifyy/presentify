"""Database layer: one adapter for SQLite and Postgres, schema setup and migration,
a background writer queue (so the video loop never waits on the network),
and an in-memory cache of the few things the video loop needs to read.
Run `python backend/db.py` for a self-test."""
import json
import os
import queue
import sqlite3
import threading
import time
from datetime import datetime, timezone

import config

# ---------------------------------------------------------------- section 1: adapter


class Database:
    """Hides SQLite/Postgres differences. Write SQL with ? placeholders; rows come back as dicts.
    Each thread should create its own Database (connections are not shared between threads)."""

    def __init__(self):
        self.backend = config.DB_BACKEND
        self.conn = None

    def connect(self):
        if self.conn is not None:
            return
        if self.backend == "sqlite":
            os.makedirs(config.DATA_DIR, exist_ok=True)
            self.conn = sqlite3.connect(config.SQLITE_PATH, timeout=10, check_same_thread=False)
            self.conn.row_factory = sqlite3.Row
            self.conn.execute("PRAGMA journal_mode = WAL")   # readers do not block the writer
            self.conn.execute("PRAGMA foreign_keys = ON")
        else:
            import psycopg2  # imported here so SQLite users do not need it installed
            self.conn = psycopg2.connect(config.DATABASE_URL, connect_timeout=5)

    def close(self):
        try:
            if self.conn is not None:
                self.conn.close()
        except Exception:
            pass
        self.conn = None

    def _sql(self, sql):
        # Why: SQLite uses ? placeholders, psycopg2 uses %s. We always write ?.
        return sql if self.backend == "sqlite" else sql.replace("?", "%s")

    def _params(self, params):
        # Why: store every time as UTC. Postgres takes datetimes directly; SQLite stores ISO text.
        out = []
        for p in params:
            if isinstance(p, datetime):
                p = p.astimezone(timezone.utc)
                if self.backend == "sqlite":
                    p = p.isoformat(timespec="seconds")
            out.append(p)
        return tuple(out)

    def _cursor(self):
        if self.backend == "sqlite":
            return self.conn.cursor()
        from psycopg2.extras import RealDictCursor
        return self.conn.cursor(cursor_factory=RealDictCursor)

    def query(self, sql, params=()):
        """Run a SELECT and return a list of dicts."""
        self.connect()
        cur = self._cursor()
        try:
            cur.execute(self._sql(sql), self._params(params))
            rows = [dict(r) for r in cur.fetchall()]
            self.conn.commit()  # ends the read transaction (Postgres)
            return rows
        except Exception:
            self.conn.rollback()
            raise

    def execute(self, sql, params=()):
        self.transaction([(sql, params)])

    def transaction(self, statements):
        """Run several (sql, params) statements as one all-or-nothing unit."""
        self.connect()
        cur = self._cursor()
        try:
            for sql, params in statements:
                cur.execute(self._sql(sql), self._params(params))
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise


def to_local(value):
    """Turn a stored timestamp (datetime or ISO text) into an aware datetime in TIMEZONE."""
    if value is None or value == "":
        return None
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(config.TZ)


# ---------------------------------------------------------------- section 2: schema and migration

SCHEMA_FILE = {"sqlite": "schema_sqlite.sql", "postgres": "schema_postgres.sql"}

# Columns added after the first version. Old databases get them via ALTER TABLE.
# (SQLite cannot ALTER ADD a UNIQUE column, so uniqueness comes from an index instead.)
MIGRATIONS = [
    ("students", "room", "TEXT"),
    ("students", "telegram_chat_id", "TEXT"),
    ("students", "link_code", "TEXT"),
    ("students", "on_leave", "SMALLINT NOT NULL DEFAULT 0"),
]


def column_exists(db, table, column):
    if db.backend == "sqlite":
        return any(r["name"] == column for r in db.query(f"PRAGMA table_info({table})"))
    rows = db.query("SELECT 1 FROM information_schema.columns "
                    "WHERE table_name = ? AND column_name = ?", (table, column))
    return bool(rows)


def init_schema(db):
    """Create missing tables, then add any missing columns. Safe to run every startup."""
    path = os.path.join(config.BASE_DIR, "sql", SCHEMA_FILE[db.backend])
    with open(path) as fh:
        # Drop comment lines first (they may contain ";"), then split into statements.
        text = "\n".join(l for l in fh if not l.strip().startswith("--"))
    statements = [s.strip() for s in text.split(";") if s.strip()]
    db.transaction([(s, ()) for s in statements])

    for table, column, coltype in MIGRATIONS:
        if not column_exists(db, table, column):
            db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {coltype}")
            print(f"[db] migrated: added {table}.{column}")
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_students_chat ON students(telegram_chat_id)")


def load_students_json():
    if not os.path.exists(config.META_FILE):
        return {}
    with open(config.META_FILE) as fh:
        return json.load(fh)


def sync_students(db):
    """Upsert every enrolled student from students.json into the database.
    The link code is only (re)set while the student has not linked Telegram yet,
    so a used code is never brought back by a restart."""
    meta = load_students_json()
    sql = ("INSERT INTO students (roll_no, name, room, link_code) VALUES (?, ?, ?, ?) "
           "ON CONFLICT (roll_no) DO UPDATE SET name = excluded.name, room = excluded.room, "
           "link_code = CASE WHEN students.telegram_chat_id IS NULL "
           "THEN excluded.link_code ELSE students.link_code END")
    db.transaction([(sql, (s["roll_no"], s["name"], s.get("room"), s.get("link_code")))
                    for s in meta.values()])
    return len(meta)