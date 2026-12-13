"""Check required PostgreSQL table metadata, without selecting application records."""
import psycopg2

from _db_connection import ConfigurationError, read_only_connection, report_error

TEXT = "text"
BIGINT = "bigint"
SMALLINT = "smallint"
TIME = "timestamp with time zone"

# Required columns in the current email-based schema. Extra columns are allowed.
EXPECTED = {
    "students": dict(roll_no=TEXT, name=TEXT, room=TEXT, enrolled_at=TIME,
                     email=TEXT, on_leave=SMALLINT),
    "attendance": dict(id=BIGINT, roll_no=TEXT, direction=TEXT, timestamp=TIME,
                       confidence="real", note=TEXT),
    "student_status": dict(roll_no=TEXT, status=TEXT, last_seen=TIME),
    "alerts": dict(id=BIGINT, type=TEXT, roll_no=TEXT, timestamp=TIME,
                   details=TEXT, snapshot_path=TEXT, sent_email=SMALLINT),
    "rollcall_sessions": dict(id=BIGINT, started_at=TIME, ended_at=TIME),
    "rollcall_entries": dict(session_id=BIGINT, roll_no=TEXT, safe=SMALLINT,
                             safe_at=TIME, marked_by=TEXT),
    "notification_log": dict(id=BIGINT, day=TEXT, roll_no=TEXT, kind=TEXT,
                             sent_at=TIME, ok=SMALLINT),
}


def check_schema(tables, columns):
    """Compare catalog metadata to the expected structure."""
    problems = []
    for table, expected_columns in EXPECTED.items():
        if table not in tables:
            problems.append(f"Missing table: {table}")
            continue
        if not tables[table]:
            problems.append(f"RLS disabled: {table}")
        for name, expected_type in expected_columns.items():
            actual = columns.get((table, name))
            if actual is None:
                problems.append(f"Missing column: {table}.{name}")
            elif actual != expected_type:
                problems.append(
                    f"Type mismatch: {table}.{name} (expected {expected_type}, got {actual})"
                )
    return problems


def main():
    try:
        with read_only_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""SELECT tablename, rowsecurity FROM pg_tables
                               WHERE schemaname = %s""", ("public",))
                tables = dict(cur.fetchall())
                cur.execute("""SELECT table_name, column_name, data_type
                               FROM information_schema.columns
                               WHERE table_schema = %s""", ("public",))
                columns = {(t, c): typ for t, c, typ in cur.fetchall()}
        problems = check_schema(tables, columns)
        if problems:
            for problem in problems:
                print("FAIL:", problem)
            print("Review the current schema and coordinate migrations with the team.")
            return 1
        print(f"PASS: All {len(EXPECTED)} required tables and column types found; RLS enabled.")
        print("No application records were read or changed.")
        return 0
    except (psycopg2.Error, ConfigurationError) as exc:
        return report_error(exc)


if __name__ == "__main__":
    raise SystemExit(main())
