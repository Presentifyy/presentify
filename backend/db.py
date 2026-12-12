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

# ---------------------------------------------------------------- section 3: writer thread


class Writer:
    """All writes go through this queue. The video loop only calls put(); a background
    thread writes, and on failure keeps the event and retries with backoff."""

    def __init__(self):
        self.q = queue.Queue()
        self.db = Database()
        self.online = True
        threading.Thread(target=self._loop, daemon=True).start()

    def put(self, statements):
        """statements: list of (sql, params), written together as one transaction."""
        self.q.put(statements)

    def _loop(self):
        while True:
            item = self.q.get()
            delay = 1
            while True:  # Why: never drop an event; retry until it is written
                try:
                    self.db.transaction(item)
                    if not self.online:
                        print("[db] database reachable again, queued events are being written")
                        self.online = True
                    break
                except Exception as e:
                    if self._is_bad_data(e):
                        print(f"[db] WARNING dropped an invalid event: {e}")
                        self.db.close()
                        break
                    if self.online:
                        print(f"[db] database unreachable ({type(e).__name__}), will keep retrying")
                        self.online = False
                    self.db.close()
                    time.sleep(delay)
                    delay = min(delay * 2, 30)
            self.q.task_done()

    @staticmethod
    def _is_bad_data(e):
        # Why: a constraint error will never succeed, so retrying it forever would block the queue.
        name = type(e).__name__
        return name in ("IntegrityError", "CheckViolation", "ForeignKeyViolation",
                        "UniqueViolation", "NotNullViolation", "ProgrammingError")


# ---------------------------------------------------------------- section 4: read cache


class Cache:
    """What the video loop needs to read, refreshed every 2 s by a poll thread.
    Reading a dict is instant, so the video never waits for the database."""

    def __init__(self, poll_seconds=2):
        self.db = Database()
        self.lock = threading.Lock()
        self.students = {}      # roll_no -> {"name", "room", "telegram_chat_id", "on_leave"}
        self.status = {}        # roll_no -> "IN" / "OUT"
        self.session_id = None  # active roll-call session id, or None
        self.safe = set()       # roll_nos already marked safe in the active session
        self.poll_seconds = poll_seconds
        self.refresh()
        threading.Thread(target=self._loop, daemon=True).start()

    def refresh(self):
        try:
            students = self.db.query("SELECT roll_no, name, room, telegram_chat_id, on_leave FROM students")
            status = self.db.query("SELECT roll_no, status FROM student_status")
            sess = self.db.query("SELECT id FROM rollcall_sessions WHERE ended_at IS NULL "
                                 "ORDER BY id DESC LIMIT 1")
            sid = sess[0]["id"] if sess else None
            safe = self.db.query("SELECT roll_no FROM rollcall_entries WHERE session_id = ? AND safe = 1",
                                 (sid,)) if sid else []
        except Exception:
            self.db.close()  # keep the last good values; the writer reports outages
            return
        with self.lock:
            self.students = {r["roll_no"]: r for r in students}
            self.status = {r["roll_no"]: r["status"] for r in status}
            self.session_id, self.safe = sid, {r["roll_no"] for r in safe}

    def _loop(self):
        while True:
            time.sleep(self.poll_seconds)
            self.refresh()

    def get_status(self, roll_no):
        with self.lock:
            return self.status.get(roll_no)

    def set_status(self, roll_no, status):
        # Why: update immediately after a local write, before the next poll.
        with self.lock:
            self.status[roll_no] = status


# ---------------------------------------------------------------- section 5: self-test


def self_test():
    print(f"Backend: {config.DB_BACKEND}"
          + (f" ({config.SQLITE_PATH})" if config.DB_BACKEND == "sqlite" else " (DATABASE_URL set)"))
    db = Database()
    init_schema(db)
    print("1. Schema created / migrated: OK")
    print(f"2. Students synced from students.json: {sync_students(db)}")

    writer = Writer()
    now = config.now()
    writer.put([("INSERT INTO attendance (roll_no, direction, timestamp, confidence, note) "
                 "VALUES (?, ?, ?, ?, ?)", (None, "UNKNOWN", now, 0.0, "self-test"))])
    writer.q.join()  # wait until the writer thread has written it
    rows = db.query("SELECT id, timestamp FROM attendance WHERE note = ? ORDER BY id DESC LIMIT 1",
                    ("self-test",))
    assert rows, "test row was not written"
    print(f"3. Writer queue wrote a test row at {to_local(rows[0]['timestamp']):%Y-%m-%d %H:%M:%S %Z}: OK")
    db.execute("DELETE FROM attendance WHERE note = ?", ("self-test",))
    print("4. Test row deleted: OK")

    cache = Cache()
    print(f"5. Cache: {len(cache.students)} students, {len(cache.status)} with a status, "
          f"active roll-call: {cache.session_id}")
    for r in db.query("SELECT roll_no, name, room, link_code, telegram_chat_id FROM students ORDER BY room"):
        linked = "linked" if r["telegram_chat_id"] else f"code {r['link_code']}"
        print(f"   - {r['name']} ({r['roll_no']}), room {r['room']}, Telegram: {linked}")
    print("Self-test passed.")


if __name__ == "__main__":
    self_test()