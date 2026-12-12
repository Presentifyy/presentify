"""All settings in one place. Values come from .env, with safe defaults."""
import os
from datetime import datetime
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

# Why: anchor paths to the project root (the folder above backend/), so the
# scripts work no matter which folder you run them from, on any OS.
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(BASE_DIR, ".env"))


def _str(name, default=""):
    return os.getenv(name, default).strip()


def _int(name, default):
    return int(_str(name, str(default)) or default)


def _float(name, default):
    return float(_str(name, str(default)) or default)


def _bool(name, default=False):
    return _str(name, str(default)).lower() in ("1", "true", "yes", "on")


def _time(name, default):
    # "22:00" -> datetime.time(22, 0)
    return datetime.strptime(_str(name, default) or default, "%H:%M").time()


def _list(name):
    # "123, -456" -> ["123", "-456"]
    return [x.strip() for x in _str(name).split(",") if x.strip()]


# Camera and recognition
CAMERA_URL = _str("CAMERA_URL", "http://192.168.18.12:8080/video")
MATCH_THRESHOLD = _float("MATCH_THRESHOLD", 0.45)
DETECT_EVERY_N_FRAMES = _int("DETECT_EVERY_N_FRAMES", 5)
COOLDOWN_SECONDS = _int("COOLDOWN_SECONDS", 45)
MIN_FACE_WIDTH = 80          # px, faces narrower than this are ignored
MIN_DET_SCORE = 0.70         # enrollment quality gate

# Database
DB_BACKEND = _str("DB_BACKEND", "sqlite").lower()
DATABASE_URL = _str("DATABASE_URL")

# Curfew and alerts
TIMEZONE = _str("TIMEZONE", "Asia/Karachi")
TZ = ZoneInfo(TIMEZONE)
CURFEW_TIME = _time("CURFEW_TIME", "22:00")
CURFEW_END = _time("CURFEW_END", "05:00")
REMINDER_MINUTES_BEFORE = _int("REMINDER_MINUTES_BEFORE", 5)
TAILGATE_WINDOW_SECONDS = _int("TAILGATE_WINDOW_SECONDS", 5)
SNAPSHOT_RETENTION_DAYS = _int("SNAPSHOT_RETENTION_DAYS", 7)
UPLOAD_SNAPSHOTS = _bool("UPLOAD_SNAPSHOTS", False)

# Email (Gmail SMTP). SMTP_PASSWORD is a Gmail App Password, not your normal password.
SMTP_HOST = _str("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = _int("SMTP_PORT", 587)
SMTP_USER = _str("SMTP_USER")
SMTP_PASSWORD = _str("SMTP_PASSWORD")
WARDEN_EMAILS = _list("WARDEN_EMAILS")
EMAIL_ENABLED = bool(SMTP_USER and SMTP_PASSWORD)

ADMIN_PASSWORD = _str("ADMIN_PASSWORD")

# Local file paths (all inside data/, which git ignores)
DATA_DIR = os.path.join(BASE_DIR, "data")
EMB_DIR = os.path.join(DATA_DIR, "embeddings")
META_FILE = os.path.join(DATA_DIR, "students.json")
SNAPSHOT_DIR = os.path.join(DATA_DIR, "snapshots")
SQLITE_PATH = os.path.join(DATA_DIR, "presentify.db")

if DB_BACKEND not in ("sqlite", "postgres"):
    raise SystemExit(f"DB_BACKEND must be sqlite or postgres, got {DB_BACKEND!r}")
if DB_BACKEND == "postgres" and not DATABASE_URL:
    raise SystemExit("DB_BACKEND=postgres needs DATABASE_URL in .env")


def now():
    """Current time as a timezone-aware datetime in the hostel's timezone."""
    return datetime.now(TZ)


if __name__ == "__main__":
    # Print settings for a quick check. Secrets are shown only as set / not set.
    print(f"CAMERA_URL            = {CAMERA_URL}")
    print(f"DB_BACKEND            = {DB_BACKEND}")
    print(f"DATABASE_URL          = {'set' if DATABASE_URL else 'not set'}")
    print(f"MATCH_THRESHOLD       = {MATCH_THRESHOLD}")
    print(f"DETECT_EVERY_N_FRAMES = {DETECT_EVERY_N_FRAMES}")
    print(f"COOLDOWN_SECONDS      = {COOLDOWN_SECONDS}")
    print(f"CURFEW                = {CURFEW_TIME:%H:%M} to {CURFEW_END:%H:%M} ({TIMEZONE})")
    print(f"REMINDER_MINUTES      = {REMINDER_MINUTES_BEFORE}")
    print(f"SMTP_USER             = {SMTP_USER or 'not set'}")
    print(f"SMTP_PASSWORD         = {'set' if SMTP_PASSWORD else 'not set'}")
    print(f"WARDEN_EMAILS         = {len(WARDEN_EMAILS)} configured")
    print(f"ADMIN_PASSWORD        = {'set' if ADMIN_PASSWORD else 'not set'}")
    print(f"Local time now        = {now():%Y-%m-%d %H:%M:%S %Z}")
