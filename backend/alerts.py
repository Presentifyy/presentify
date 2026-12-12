"""Alerts: snapshots (stay on this laptop), alert rows, and fail-safe email messages."""
import os
import threading
import time
from datetime import datetime, timedelta

import cv2
import smtplib
from email.message import EmailMessage

import config

INSERT_ALERT = ("INSERT INTO alerts (type, roll_no, timestamp, details, snapshot_path, sent_email) "
                "VALUES (?, ?, ?, ?, ?, 0)")
MARK_SENT = "UPDATE alerts SET sent_email = 1 WHERE type = ? AND timestamp = ?"


def cleanup_snapshots():
    """Delete snapshots older than SNAPSHOT_RETENTION_DAYS. Why: they are biometric data."""
    os.makedirs(config.SNAPSHOT_DIR, exist_ok=True)
    cutoff = time.time() - config.SNAPSHOT_RETENTION_DAYS * 86400
    removed = 0
    for name in os.listdir(config.SNAPSHOT_DIR):
        path = os.path.join(config.SNAPSHOT_DIR, name)
        if os.path.isfile(path) and os.path.getmtime(path) < cutoff:
            os.remove(path)
            removed += 1
    if removed:
        print(f"[alerts] deleted {removed} old snapshots")


def save_snapshot(frame, kind, bbox=None):
    """Save a face crop (bbox given) or the full frame. Returns the file name."""
    img = frame
    if bbox is not None:
        h, w = frame.shape[:2]
        x1, y1, x2, y2 = map(int, bbox)
        m = (x2 - x1) // 3  # margin so the crop shows the whole head
        img = frame[max(0, y1 - m):min(h, y2 + m), max(0, x1 - m):min(w, x2 + m)]
    name = f"{kind}_{datetime.now():%Y%m%d_%H%M%S}.jpg"
    cv2.imwrite(os.path.join(config.SNAPSHOT_DIR, name), img)
    return name


def send_email(recipients, subject, body, on_success=None):
    """Send a plain-text email in a background thread. Never raises, never blocks the video.
    Text only: names, roll numbers, rooms, status and times, never face images."""
    if not config.EMAIL_ENABLED or not recipients:
        return  # email not configured: skip sending, everything else still works

    def worker():
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = config.SMTP_USER, ", ".join(recipients), subject
        msg.set_content(body)
        try:
            with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=10) as smtp:
                smtp.starttls()
                smtp.login(config.SMTP_USER, config.SMTP_PASSWORD)
                smtp.send_message(msg)
            if on_success:
                on_success()
        except Exception as e:  # print the error type only, never the password
            print(f"[email] WARNING send failed: {type(e).__name__}")

    threading.Thread(target=worker, daemon=True).start()


def create_alert(writer, kind, roll_no, details, snapshot=None, email=None):
    """Queue the alert row. If email=(subject, body) is given, email the wardens and
    set sent_email = 1 only after it succeeds."""
    ts = config.now()
    writer.put([(INSERT_ALERT, (kind, roll_no, ts, details, snapshot))])
    if email:
        send_email(config.WARDEN_EMAILS, email[0], email[1],
                   on_success=lambda: writer.put([(MARK_SENT, (kind, ts))]))
    print(f"[alert] {kind}: {details}")


def in_curfew(now):
    """True between CURFEW_TIME and CURFEW_END. Handles windows that cross midnight (22:00 -> 05:00)."""
    t, start, end = now.time(), config.CURFEW_TIME, config.CURFEW_END
    if start <= end:
        return start <= t < end
    return t >= start or t < end
