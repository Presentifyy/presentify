-- Presentify schema, SQLite version (dev and offline demo). db.py runs this automatically.
CREATE TABLE IF NOT EXISTS students (
    roll_no TEXT PRIMARY KEY, name TEXT NOT NULL, room TEXT,
    enrolled_at TEXT DEFAULT (datetime('now','localtime')),
    email TEXT,
    on_leave INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1        -- 0 = removed by the warden (history kept)
);
CREATE TABLE IF NOT EXISTS attendance (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    roll_no TEXT REFERENCES students(roll_no),
    direction TEXT NOT NULL CHECK (direction IN ('IN','OUT','SAFE','UNKNOWN')),
    timestamp TEXT NOT NULL, confidence REAL, note TEXT
);
CREATE TABLE IF NOT EXISTS student_status (
    roll_no TEXT PRIMARY KEY REFERENCES students(roll_no),
    status TEXT NOT NULL CHECK (status IN ('IN','OUT')), last_seen TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    type TEXT NOT NULL CHECK (type IN ('LATE_ENTRY','TAILGATING','UNKNOWN_FACE')),
    roll_no TEXT REFERENCES students(roll_no), timestamp TEXT NOT NULL,
    details TEXT, snapshot_path TEXT, sent_email INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS rollcall_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT, started_at TEXT NOT NULL, ended_at TEXT
);
CREATE TABLE IF NOT EXISTS rollcall_entries (
    session_id INTEGER NOT NULL REFERENCES rollcall_sessions(id),
    roll_no TEXT NOT NULL REFERENCES students(roll_no),
    safe INTEGER NOT NULL DEFAULT 0, safe_at TEXT,
    marked_by TEXT CHECK (marked_by IN ('camera','manual')),
    PRIMARY KEY (session_id, roll_no)
);
CREATE TABLE IF NOT EXISTS notification_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT, day TEXT NOT NULL, roll_no TEXT,
    kind TEXT NOT NULL CHECK (kind IN ('STUDENT_REMINDER','WARDEN_SUMMARY','RESOLVED_STUDENT','RESOLVED_WARDEN','CURFEW_FINAL')),
    sent_at TEXT NOT NULL, ok INTEGER NOT NULL DEFAULT 1, UNIQUE (day, roll_no, kind)
);
CREATE INDEX IF NOT EXISTS idx_att_time ON attendance(timestamp);
CREATE INDEX IF NOT EXISTS idx_att_roll_time ON attendance(roll_no, timestamp);
CREATE INDEX IF NOT EXISTS idx_alerts_time ON alerts(timestamp);
