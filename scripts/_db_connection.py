"""Shared helpers for read-only PostgreSQL diagnostics."""
import os
from contextlib import contextmanager
from pathlib import Path

import psycopg2
from dotenv import load_dotenv


class ConfigurationError(Exception):
    """A required local configuration value is missing."""


@contextmanager
def read_only_connection():
    """Connect with TLS and start read-only transactions; never log the DSN."""
    root = Path(__file__).resolve().parents[1]
    load_dotenv(root / ".env")
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        raise ConfigurationError("DATABASE_URL is missing from the environment or .env.")

    # Preserve stronger TLS settings already supplied by the user.
    settings = psycopg2.extensions.parse_dsn(url)
    mode = settings.get("sslmode", "require")
    if mode not in {"require", "verify-ca", "verify-full"}:
        raise ConfigurationError("Use sslmode=require or stronger in DATABASE_URL.")

    conn = psycopg2.connect(url, connect_timeout=10, sslmode=mode)
    try:
        conn.set_session(readonly=True, autocommit=False)
        yield conn
    finally:
        conn.close()  # Closing rolls back an open transaction.


def report_error(exc):
    """Print a safe diagnostic without exposing a URL or credentials."""
    if isinstance(exc, ConfigurationError):
        print(f"FAIL: {exc}")
    else:
        code = getattr(exc, "pgcode", None)
        suffix = f" (SQLSTATE {code})" if code else ""
        print(f"FAIL: {type(exc).__name__}{suffix}.")
        print("Check the database URL, password, TLS, network and project status.")
    return 1
