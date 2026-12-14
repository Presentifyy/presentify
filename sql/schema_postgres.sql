-- Presentify schema, Postgres version (Supabase). Paste into Supabase > SQL Editor > Run.
-- db.py also runs it automatically; every statement is safe to run twice.
CREATE TABLE IF NOT EXISTS students (
    roll_no TEXT PRIMARY KEY, name TEXT NOT NULL, room TEXT,
    enrolled_at TIMESTAMPTZ DEFAULT now(),
    email TEXT,
    on_leave SMALLINT NOT NULL DEFAULT 0,
    active SMALLINT NOT NULL DEFAULT 1       -- 0 = removed by the warden (history kept)
);
CREATE TABLE IF NOT EXISTS attendance (
    id BIGSERIAL PRIMARY KEY,
    roll_no TEXT REFERENCES students(roll_no),
    direction TEXT NOT NULL CHECK (direction IN ('IN','OUT','SAFE','UNKNOWN')),
    timestamp TIMESTAMPTZ NOT NULL, confidence REAL, note TEXT
);
CREATE TABLE IF NOT EXISTS student_status (
    roll_no TEXT PRIMARY KEY REFERENCES students(roll_no),
    status TEXT NOT NULL CHECK (status IN ('IN','OUT')), last_seen TIMESTAMPTZ NOT NULL
);
CREATE TABLE IF NOT EXISTS alerts (
    id BIGSERIAL PRIMARY KEY,
    type TEXT NOT NULL CHECK (type IN ('LATE_ENTRY','TAILGATING','UNKNOWN_FACE')),
    roll_no TEXT REFERENCES students(roll_no), timestamp TIMESTAMPTZ NOT NULL,
    details TEXT, snapshot_path TEXT, sent_email SMALLINT NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS rollcall_sessions (
    id BIGSERIAL PRIMARY KEY, started_at TIMESTAMPTZ NOT NULL, ended_at TIMESTAMPTZ
);
CREATE TABLE IF NOT EXISTS rollcall_entries (
    session_id BIGINT NOT NULL REFERENCES rollcall_sessions(id),
    roll_no TEXT NOT NULL REFERENCES students(roll_no),
    safe SMALLINT NOT NULL DEFAULT 0, safe_at TIMESTAMPTZ,
    marked_by TEXT CHECK (marked_by IN ('camera','manual')),
    PRIMARY KEY (session_id, roll_no)
);
CREATE TABLE IF NOT EXISTS notification_log (
    id BIGSERIAL PRIMARY KEY, day TEXT NOT NULL, roll_no TEXT,
    kind TEXT NOT NULL CHECK (kind IN ('STUDENT_REMINDER','WARDEN_SUMMARY','RESOLVED_STUDENT','RESOLVED_WARDEN','CURFEW_FINAL')),
    sent_at TIMESTAMPTZ NOT NULL, ok SMALLINT NOT NULL DEFAULT 1, UNIQUE (day, roll_no, kind)
);
CREATE INDEX IF NOT EXISTS idx_att_time ON attendance(timestamp);
CREATE INDEX IF NOT EXISTS idx_att_roll_time ON attendance(roll_no, timestamp);
CREATE INDEX IF NOT EXISTS idx_alerts_time ON alerts(timestamp);

-- Row-level security ON with no policies: Supabase's public API (anon key) sees nothing.
-- Our apps connect with the database URL as the table owner, which bypasses RLS.
ALTER TABLE students ENABLE ROW LEVEL SECURITY;
ALTER TABLE attendance ENABLE ROW LEVEL SECURITY;
ALTER TABLE student_status ENABLE ROW LEVEL SECURITY;
ALTER TABLE alerts ENABLE ROW LEVEL SECURITY;
ALTER TABLE rollcall_sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE rollcall_entries ENABLE ROW LEVEL SECURITY;
ALTER TABLE notification_log ENABLE ROW LEVEL SECURITY;
