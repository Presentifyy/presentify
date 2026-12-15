"""Enroll one student: capture 8 good face samples, save an averaged template."""
import json
import os
import re
import time

import cv2
import numpy as np
from insightface.app import FaceAnalysis

import config
from camera_reader import CameraReader

NUM_SAMPLES = 8
WARN_EVERY_SECONDS = 5   # print "no frame" at most this often


def load_meta():
    if os.path.exists(config.META_FILE):
        with open(config.META_FILE) as fh:
            return json.load(fh)
    return {}


def check_face(faces):
    """Return (problem_text, None) or (None, good_face)."""
    if len(faces) == 0:
        return "No face found", None
    if len(faces) > 1:
        return "Only one person in frame", None
    f = faces[0]
    if f.bbox[2] - f.bbox[0] < config.MIN_FACE_WIDTH:
        return "Move closer", None
    if f.det_score < config.MIN_DET_SCORE:
        return "Face not clear", None
    return None, f


def capture_samples(app, name):
    cam = CameraReader("enroll", config.CAMERA_URL)
    samples, last_warn = [], 0.0
    try:
        while len(samples) < NUM_SAMPLES:
            frame = cam.read()
            key = cv2.waitKey(30) & 0xFF
            if key in (ord("q"), ord("Q")):
                break
            if frame is None:
                if time.monotonic() - last_warn > WARN_EVERY_SECONDS:
                    print("Waiting for camera frames... check CAMERA_URL and Wi-Fi.")
                    last_warn = time.monotonic()
                continue

            problem, ok_face = check_face(app.get(frame))
            if ok_face is not None:
                x1, y1, x2, y2 = map(int, ok_face.bbox)
                cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 2)
                status, color = "READY - press SPACE", (0, 255, 0)
                if key == ord(" "):
                    samples.append(ok_face.normed_embedding.copy())
                    print(f"Captured {len(samples)}/{NUM_SAMPLES}")
            else:
                status, color = problem, (0, 0, 255)

            cv2.putText(frame, status, (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 1, color, 2)
            cv2.putText(frame, f"{name}: {len(samples)}/{NUM_SAMPLES}", (20, 80),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2)
            cv2.imshow("enroll", frame)
    finally:
        cam.stop()
        cv2.destroyAllWindows()
    return samples


def build_template(samples):
    """Average the samples and re-normalize, so matching is a plain dot product."""
    samples = np.array(samples)
    template = samples.mean(axis=0)
    template /= np.linalg.norm(template)
    sims = samples @ template
    print(f"Sample similarity to template: min={sims.min():.2f}, mean={sims.mean():.2f}")
    if sims.min() < 0.5:
        print("WARNING: one sample is very different from the rest. "
              "Consider re-enrolling with steadier, better-lit captures.")
    return template, samples


def save_to_db(roll_no, name, room, email):
    """Write this student to the database straight away (also re-activates a removed student).
    Why: the dashboard should show a new student without restarting the recognizer."""
    import db
    d = db.Database()
    try:
        db.init_schema(d)
        d.execute("INSERT INTO students (roll_no, name, room, email, active) VALUES (?, ?, ?, ?, 1) "
                  "ON CONFLICT (roll_no) DO UPDATE SET name = excluded.name, room = excluded.room, "
                  "email = excluded.email, active = 1", (roll_no, name, room, email or None))
        print(f"Saved to the {config.DB_BACKEND} database. It appears on the dashboard within a few seconds.")
    except Exception as e:  # the local files are already saved, so nothing is lost
        print(f"WARNING: could not reach the database ({type(e).__name__}). "
              "The student is saved locally and will be added when recognize.py starts.")
    finally:
        d.close()


def main():
    name = input("Full name: ").strip()
    roll_no = input("Roll no: ").strip()
    room = input("Room: ").strip()
    email = input("Email (for curfew reminders, optional): ").strip()
    if not name or not roll_no or not room:
        raise SystemExit("Name, roll no and room are required.")
    safe_id = re.sub(r"[^A-Za-z0-9_-]", "_", roll_no)

    print("Loading model...")
    app = FaceAnalysis(name="buffalo_l", providers=["CPUExecutionProvider"])
    app.prepare(ctx_id=-1, det_size=(640, 640))

    samples = capture_samples(app, name)
    if len(samples) < NUM_SAMPLES:
        raise SystemExit("Cancelled, nothing saved.")
    template, samples = build_template(samples)

    os.makedirs(config.EMB_DIR, exist_ok=True)
    np.savez(os.path.join(config.EMB_DIR, f"{safe_id}.npz"), template=template, samples=samples)

    meta = load_meta()
    meta[safe_id] = {"name": name, "roll_no": roll_no, "room": room, "email": email}
    with open(config.META_FILE, "w") as fh:
        json.dump(meta, fh, indent=2)

    print(f"Saved {name} ({roll_no}), room {room}.")
    print(f"Reminder emails go to: {email or 'nobody (no email given)'}")
    save_to_db(roll_no, name, room, email)


if __name__ == "__main__":
    main()
