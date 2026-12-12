"""Alerts: snapshots (stay on this laptop), alert rows, and fail-safe Telegram messages."""
import os
import threading
import time
from datetime import datetime, timedelta

import cv2
import requests

import config

INSERT_ALERT = ("INSERT INTO alerts (type, roll_no, timestamp, details, snapshot_path, sent_telegram) "
                "VALUES (?, ?, ?, ?, ?, 0)")
MARK_SENT = "UPDATE alerts SET sent_telegram = 1 WHERE type = ? AND timestamp = ?"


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


def send_telegram(chat_ids, text, on_success=None):
    """Send text in a background thread (5 s timeout). Never raises, never blocks the video."""
    if not config.TELEGRAM_BOT_TOKEN or not chat_ids:
        return  # no token: skip sending, everything else still works

    def worker():
        url = f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/sendMessage"
        ok_all = True
        for chat in chat_ids:
            try:
                r = requests.post(url, data={"chat_id": chat, "text": text}, timeout=5)
                ok_all &= r.ok
                if not r.ok:
                    print(f"[telegram] WARNING send failed: HTTP {r.status_code}")
            except Exception as e:  # message only, never the URL (it contains the token)
                ok_all = False
                print(f"[telegram] WARNING send failed: {type(e).__name__}")
        if ok_all and on_success:
            on_success()

    threading.Thread(target=worker, daemon=True).start()


def create_alert(writer, kind, roll_no, details, snapshot=None, telegram_text=None):
    """Queue the alert row; if a Telegram text is given, send it to the wardens and
    set sent_telegram = 1 only after it succeeds."""
    ts = config.now()
    writer.put([(INSERT_ALERT, (kind, roll_no, ts, details, snapshot))])
    if telegram_text:
        send_telegram(config.WARDEN_CHAT_IDS, telegram_text,
                      on_success=lambda: writer.put([(MARK_SENT, (kind, ts))]))
    print(f"[alert] {kind}: {details}")


def in_curfew(now):
    """True between CURFEW_TIME and CURFEW_END. Handles windows that cross midnight (22:00 -> 05:00)."""
    t, start, end = now.time(), config.CURFEW_TIME, config.CURFEW_END
    if start <= end:
        return start <= t < end
    return t >= start or t < end
