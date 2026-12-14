"""Live loop: camera -> detect -> match -> vote -> attendance rules -> writer queue.
Keys: i = ENTRY, o = EXIT, s = SAFE (during a roll-call), r = send curfew reminders now (demo), q = quit.  Run with --demo for a 5 s cooldown."""
import argparse
import threading
import time
import warnings

import cv2
from insightface.app import FaceAnalysis

import config
from curfew_notifier import CurfewNotifier
import alerts
import db
from camera_reader import CameraReader
from matcher import Cooldown, Matcher, Voter

warnings.filterwarnings("ignore", category=FutureWarning)  # harmless scikit-image notice

GREEN, RED, WHITE = (0, 200, 0), (0, 0, 255), (255, 255, 255)
MODE_KEYS = {ord("i"): "ENTRY", ord("I"): "ENTRY", ord("o"): "EXIT", ord("O"): "EXIT",
             ord("s"): "SAFE", ord("S"): "SAFE"}

INSERT_ATT = ("INSERT INTO attendance (roll_no, direction, timestamp, confidence, note) "
              "VALUES (?, ?, ?, ?, ?)")
UPSERT_STATUS = ("INSERT INTO student_status (roll_no, status, last_seen) VALUES (?, ?, ?) "
                 "ON CONFLICT (roll_no) DO UPDATE SET status = excluded.status, last_seen = excluded.last_seen")
TOUCH_STATUS = "UPDATE student_status SET last_seen = ? WHERE roll_no = ?"
MARK_SAFE = ("INSERT INTO rollcall_entries (session_id, roll_no, safe, safe_at, marked_by) "
             "VALUES (?, ?, 1, ?, 'camera') ON CONFLICT (session_id, roll_no) "
             "DO UPDATE SET safe = 1, safe_at = excluded.safe_at, marked_by = 'camera'")
ALERT_COOLDOWN = 30  # seconds between unknown-face / tailgating alerts


class Recognizer:
    def __init__(self, cooldown_seconds):
        self.app = FaceAnalysis(name="buffalo_l", providers=["CPUExecutionProvider"])
        self.app.prepare(ctx_id=-1, det_size=(640, 640))
        self.matcher, self.voter, self.cooldown = Matcher(), Voter(), Cooldown()
        self.cooldown_seconds = cooldown_seconds
        setup = db.Database()           # one-time setup on the main thread
        db.init_schema(setup)
        db.sync_students(setup)
        setup.close()
        self.writer, self.cache = db.Writer(), db.Cache()
        self.notifier = CurfewNotifier(self.writer)
        self.pending_mode = (None, 0.0)  # (mode, deadline) for the curfew-window double press
        self.mode, self.results, self.flash = "ENTRY", [], {}  # flash: roll_no -> (text, until)
        self.last_known, self.last_unknown = 0.0, 0.0  # times of the latest confirmations
        alerts.cleanup_snapshots()

    def detect(self, frame):
        """Fresh detection: match every face, then vote. Only fresh results are ever logged."""
        self.results = []
        for f in self.app.get(frame):
            if f.bbox[2] - f.bbox[0] < config.MIN_FACE_WIDTH:
                continue  # tiny faces give unreliable embeddings
            roll, name, score = self.matcher.match(f.normed_embedding)
            if roll and self.cache.students and roll not in self.cache.students:
                roll, name = None, "UNKNOWN"  # Why: student was removed on the dashboard
            self.results.append((f.bbox, roll, name, score))
        self.voter.add_cycle(r[1] or "UNKNOWN" for r in self.results)
        for bbox, roll, name, score in self.results:
            if roll and self.voter.confirmed(roll):
                self.last_known = time.monotonic()
                self.on_confirmed(roll, name, score)
        unknown = [r for r in self.results if r[1] is None]
        if unknown and self.voter.confirmed("UNKNOWN"):
            self.last_unknown = time.monotonic()
            self.on_unknown(frame, unknown[0])
        self.check_tailgating(frame)

    def on_unknown(self, frame, result):
        """Confirmed unknown face: cropped snapshot (kept locally) + UNKNOWN_FACE alert."""
        if not self.cooldown.ready("UNKNOWN", ALERT_COOLDOWN):
            return
        bbox, _, _, score = result
        snap = alerts.save_snapshot(frame, "unknown", bbox)
        self.writer.put([(INSERT_ATT, (None, "UNKNOWN", config.now(), round(score, 3), None))])
        alerts.create_alert(self.writer, "UNKNOWN_FACE", None,
                            f"Unknown face at {self.mode} (best score {score:.2f})", snap)

    def check_tailgating(self, frame):
        """Heuristic: in ENTRY mode, flag (a) one frame with 2+ faces where at least one is
        unknown, or (b) a known and an unknown face confirmed within TAILGATE_WINDOW_SECONDS."""
        if self.mode != "ENTRY":
            return
        known = [r for r in self.results if r[1]]
        crowded = len(self.results) >= 2 and len(known) < len(self.results)
        close_in_time = (self.last_known and self.last_unknown and
                         abs(self.last_known - self.last_unknown) <= config.TAILGATE_WINDOW_SECONDS)
        if not (crowded or close_in_time) or not self.cooldown.ready("TAILGATE", ALERT_COOLDOWN):
            return
        self.last_known = self.last_unknown = 0.0  # one alert per pair
        who = self.student_text(known[0][1]) if known else "another unrecognized person"
        now = config.now()
        snap = alerts.save_snapshot(frame, "tailgate")
        alerts.create_alert(self.writer, "TAILGATING", known[0][1] if known else None,
                            f"Unknown person entered with {who}", snap,
                            email=("Presentify: tailgating alert",
                                   f"Unknown person entered with {who}\nTime: {now:%H:%M}\n"
                                   f"A snapshot is stored on the recognizer laptop."))

    def student_text(self, roll):
        s = self.cache.students.get(roll, {})
        return f"{s.get('name', roll)} ({roll}, room {s.get('room', '?')})"

    def on_confirmed(self, roll, name, score):
        """ENTRY -> IN, EXIT -> OUT. No duplicate row if the status would not change."""
        if not self.cooldown.ready((roll, self.mode), self.cooldown_seconds):
            return
        if self.mode == "SAFE":
            self.mark_safe(roll, name, score)
            return
        new, now = ("IN" if self.mode == "ENTRY" else "OUT"), config.now()
        current = self.cache.get_status(roll)
        if current == new:
            self.writer.put([(TOUCH_STATUS, (now, roll))])
            self.show(roll, f"already {new}")
            return
        note = "no prior IN" if new == "OUT" and current is None else None
        self.writer.put([(INSERT_ATT, (roll, new, now, round(score, 3), note)),
                         (UPSERT_STATUS, (roll, new, now))])  # one transaction
        self.cache.set_status(roll, new)                      # update cache immediately
        self.show(roll, f"marked {new} {now:%H:%M}")
        if new == "IN":  # check in the background: it reads the database, the video must not wait
            threading.Thread(target=self.check_self_correction, args=(roll, name, now), daemon=True).start()
        if new == "IN" and alerts.in_curfew(now):
            s = self.cache.students.get(roll, {})
            alerts.create_alert(self.writer, "LATE_ENTRY", roll, f"Entered at {now:%H:%M} after curfew",
                                email=(f"Presentify: late entry, {name}",
                                       f"Name: {name}\nRoll no: {roll}\n"
                                       f"Room: {s.get('room', '?')}\nTime: {now:%H:%M}"))
        print(f"[{now:%H:%M:%S}] {name} ({roll}) -> {new}  score={score:.2f}" + (f"  ({note})" if note else ""))

    def check_self_correction(self, roll, name, now):
        """A flagged student who got a reminder today scanned in: tag the row and confirm by email."""
        room = self.cache.students.get(roll, {}).get("room", "?")
        if self.notifier.on_marked_in(roll, name, room, now):
            self.writer.put([("UPDATE attendance SET note = 'self-correction' "
                              "WHERE roll_no = ? AND timestamp = ? AND direction = 'IN'", (roll, now))])
            self.show(roll, "MARKED PRESENT", seconds=3)
            print(f"[curfew] self-correction: {name} ({roll}) is now inside")

    def request_mode(self, mode):
        """During the curfew window, leaving ENTRY needs a second key press within 3 s."""
        if self.mode == "ENTRY" and mode != "ENTRY" and self.notifier.in_reminder_window():
            want, deadline = self.pending_mode
            if want != mode or time.monotonic() > deadline:
                self.pending_mode = (mode, time.monotonic() + 3)
                print(f"Curfew window: press again within 3 s to switch to {mode}")
                return
        self.pending_mode = (None, 0.0)
        self.set_mode(mode)

    def show(self, roll, text, seconds=2):
        self.flash[roll] = (text, time.monotonic() + seconds)

    def mark_safe(self, roll, name, score):
        """Emergency roll-call: a scan at the assembly point marks the student safe."""
        sid, now = self.cache.session_id, config.now()
        if sid is None:
            self.set_mode("ENTRY")  # roll-call ended on the dashboard
            return
        if roll in self.cache.safe:
            self.show(roll, "already SAFE")
            return
        self.writer.put([(MARK_SAFE, (sid, roll, now)),
                         (INSERT_ATT, (roll, "SAFE", now, round(score, 3), f"roll-call {sid}"))])
        self.cache.safe.add(roll)
        self.show(roll, f"SAFE {now:%H:%M}")
        print(f"[{now:%H:%M:%S}] {name} ({roll}) -> SAFE (roll-call {sid})")

    def set_mode(self, mode):
        if mode == "SAFE" and self.cache.session_id is None:
            print("SAFE mode needs an active roll-call. Start one on the dashboard.")
            return
        if mode != self.mode:
            self.mode = mode
            self.voter.clear()  # Why: votes from the old mode must not count in the new one

    def draw(self, frame):
        for bbox, roll, name, score in self.results:
            x1, y1, x2, y2 = map(int, bbox)
            color = GREEN if roll else RED
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
            cv2.putText(frame, f"{name} {score:.2f}", (x1, y1 - 10 if y1 > 30 else y2 + 25),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2)
            text, until = self.flash.get(roll, ("", 0))
            if roll and time.monotonic() < until:
                cv2.putText(frame, text, (x1, y2 + 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, color, 2)
        if self.mode == "SAFE" and self.cache.session_id is None:
            self.set_mode("ENTRY")  # Why: SAFE is only valid while a roll-call is active
        cv2.putText(frame, f"MODE: {self.mode}", (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 1, WHITE, 2)
        if self.notifier.in_reminder_window():
            cv2.putText(frame, "CURFEW WINDOW: ENTRY MODE", (20, 80), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 165, 255), 2)
        if self.pending_mode[0] and time.monotonic() < self.pending_mode[1]:
            cv2.putText(frame, f"Press again to switch to {self.pending_mode[0]}", (20, 115),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 165, 255), 2)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo", action="store_true", help="5 second cooldown for live demos")
    args = parser.parse_args()
    rec = Recognizer(5 if args.demo else config.COOLDOWN_SECONDS)
    cam = CameraReader("cam1", config.CAMERA_URL)
    count = 0
    try:
        while True:
            frame = cam.read()
            if frame is None:
                rec.results = []  # never reuse boxes from a frozen stream
            else:
                count += 1
                if count % config.DETECT_EVERY_N_FRAMES == 0:
                    rec.detect(frame)
                rec.draw(frame)
                cv2.imshow("Presentify", frame)
            key = cv2.waitKey(30) & 0xFF
            if key in MODE_KEYS:
                rec.request_mode(MODE_KEYS[key])
            elif key in (ord("r"), ord("R")):  # demo: run the reminder step now
                threading.Thread(target=rec.notifier.run_reminders, kwargs={"force": True}, daemon=True).start()
            elif key in (ord("q"), ord("Q")):
                break
    finally:
        cam.stop()
        cv2.destroyAllWindows()
        rec.writer.q.join()  # Why: flush queued events before exiting


if __name__ == "__main__":
    main()
