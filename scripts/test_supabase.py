"""Verify PostgreSQL connectivity without reading or writing application data."""
import psycopg2

from _db_connection import ConfigurationError, read_only_connection, report_error


def main():
    try:
        with read_only_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                if cur.fetchone() != (1,):
                    print("FAIL: Unexpected response to SELECT 1.")
                    return 1
                cur.execute("SHOW transaction_read_only")
                if cur.fetchone() != ("on",):
                    print("FAIL: Transaction is not read-only.")
                    return 1
        print("PASS: PostgreSQL connection and read-only query succeeded.")
        return 0
    except (psycopg2.Error, ConfigurationError) as exc:
        return report_error(exc)


if __name__ == "__main__":
    raise SystemExit(main())
