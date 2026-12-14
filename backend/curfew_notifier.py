"""Curfew scheduler (background thread, checks every 15 s).
At curfew minus REMINDER_MINUTES_BEFORE: email each flagged student, then the warden a summary.
At curfew: email the warden the final list of students still not inside.
notification_log makes every step happen at most once per day, even after a restart."""
import threading
import time
from datetime import datetime, timedelta

import alerts
import config
import db

CLAIM = ("INSERT INTO notification_log (day, roll_no, kind, sent_at, ok) VALUES (?, ?, ?, ?, 0) "
         "ON CONFLICT (day, roll_no, kind) DO NOTHING")
MARK_OK = "UPDATE notification_log SET ok = 1 WHERE day = ? AND roll_no = ? AND kind = ?"
WARDEN = ""  # roll_no used for warden rows (NULLs would not trigger the UNIQUE guard)


class CurfewNotifier:
    def __init__(self, writer):
        self.db, self.writer = db.Database(), writer
        self.lock = threading.Lock()
        threading.Thread(target=self._loop, daemon=True).start()

    # ------------------------------------------------------------ time helpers
    def curfew_at(self, now):
        return datetime.combine(now.date(), config.CURFEW_TIME, config.TZ)

    def in_reminder_window(self, now=None):
        """True from curfew minus N minutes until curfew. Used for the on-screen banner too."""
        now = now or config.now()
        c = self.curfew_at(now)
        return c - timedelta(minutes=config.REMINDER_MINUTES_BEFORE) <= now < c

    # ------------------------------------------------------------ database helpers
    def claim(self, day, roll, kind):
        """Insert the log row; True only the first time today. Why: no duplicate emails after a restart."""
        before = self.db.query("SELECT 1 FROM notification_log WHERE day = ? AND roll_no = ? AND kind = ?",
                               (day, roll, kind))
        if before:
            return False
        self.db.execute(CLAIM, (day, roll, kind, config.now()))
        return True

    def flagged(self):
        """Students not marked IN (OUT or never seen) and not on approved leave."""
        return self.db.query(
            "SELECT s.roll_no, s.name, s.room, s.email FROM students s "
            "LEFT JOIN student_status st ON st.roll_no = s.roll_no "
            "WHERE s.on_leave = 0 AND s.active = 1 AND (st.status IS NULL OR st.status <> 'IN') ORDER BY s.room, s.name")

    def send(self, to, subject, body, day, roll, kind):
        """Email in the background; mark the log row ok only if the send succeeded."""
        alerts.send_email(to, subject, body,
                          on_success=lambda: self.writer.put([(MARK_OK, (day, roll, kind))]))
        time.sleep(0.05)  # gentle pacing between messages

    # ------------------------------------------------------------ the three steps
    def run_reminders(self, force=False):
        """Reminder step. force=True is the 'r' demo key: ignores the clock and the once-per-day guard."""
        with self.lock:
            now, day = config.now(), config.now().date().isoformat()
            if not force and not self.claim(day, WARDEN, "WARDEN_SUMMARY"):
                return
            curfew = f"{config.CURFEW_TIME:%H:%M}"
            students = self.flagged()
            for s in students:
                if self.claim(day, s["roll_no"], "STUDENT_REMINDER") or force:
                    if s["email"]:
                        self.send([s["email"]], f"Curfew in {config.REMINDER_MINUTES_BEFORE} minutes ({curfew})",
                                  f"Hi {s['name']},\n\nCurfew in {config.REMINDER_MINUTES_BEFORE} minutes ({curfew}).\n"
                                  "The system does not have you marked inside the hostel.\n"
                                  "- If you are already inside: go to the entrance camera and scan your face (ENTRY).\n"
                                  "- If you are outside: please head back now.\n\nPresentify",
                                  day, s["roll_no"], "STUDENT_REMINDER")
            no_email = [s for s in students if not s["email"]]
            lines = [f"{s['name']} ({s['roll_no']}), room {s['room']}" for s in students]
            body = (f"{len(students)} students are not marked inside, {curfew} curfew.\n\n" + "\n".join(lines)
                    + (f"\n\nNo email on file: " + ", ".join(s["name"] for s in no_email) if no_email else ""))
            self.send(config.WARDEN_EMAILS, f"Curfew reminder: {len(students)} students flagged", body,
                      day, WARDEN, "WARDEN_SUMMARY")
            print(f"[curfew] reminders done: {len(students)} flagged, {len(no_email)} without email")

    def run_final(self):
        now, day = config.now(), config.now().date().isoformat()
        if not self.claim(day, WARDEN, "CURFEW_FINAL"):
            return
        students = self.flagged()
        body = "Still not marked inside at curfew:\n\n" + (
            "\n".join(f"{s['name']} ({s['roll_no']}), room {s['room']}" for s in students) or "Nobody. All present.")
        self.send(config.WARDEN_EMAILS, f"Curfew {now:%H:%M}: {len(students)} not inside", body,
                  day, WARDEN, "CURFEW_FINAL")
        print(f"[curfew] final list sent: {len(students)} not inside")

    def on_marked_in(self, roll, name, room, now):
        """Self-correction: a student who got a reminder today has now scanned in.
        Returns True so the recognizer can note it and show MARKED PRESENT."""
        day = now.date().isoformat()
        try:
            reminded = self.db.query("SELECT 1 FROM notification_log WHERE day = ? AND roll_no = ? "
                                     "AND kind = 'STUDENT_REMINDER'", (day, roll))
            if not reminded or not self.claim(day, roll, "RESOLVED_STUDENT"):
                return False
            email = self.db.query("SELECT email FROM students WHERE roll_no = ?", (roll,))
            if email and email[0]["email"]:
                self.send([email[0]["email"]], "You are marked inside",
                          f"You are now marked inside ({now:%H:%M}). Thanks.", day, roll, "RESOLVED_STUDENT")
            if self.claim(day, roll, "RESOLVED_WARDEN"):
                self.send(config.WARDEN_EMAILS, f"Resolved: {name}",
                          f"Resolved: {name} ({roll}, room {room}) is now marked inside, self-scan at {now:%H:%M}",
                          day, roll, "RESOLVED_WARDEN")
            return True
        except Exception as e:
            self.db.close()
            print(f"[curfew] WARNING self-correction check failed: {type(e).__name__}")
            return False

    def _loop(self):
        while True:
            try:
                now = config.now()
                if self.in_reminder_window(now):   # also the catch-up if started inside the window
                    self.run_reminders()
                c = self.curfew_at(now)
                if c <= now < c + timedelta(hours=1):
                    self.run_final()
            except Exception as e:
                self.db.close()
                print(f"[curfew] WARNING scheduler step failed, will retry: {type(e).__name__}")
            time.sleep(15)
