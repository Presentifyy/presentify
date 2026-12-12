"""Live loop. Milestone 3: detect + match, show name and score. Rules come in Milestone 4."""
import warnings

import cv2
from insightface.app import FaceAnalysis

import config
from camera_reader import CameraReader
from matcher import Matcher

warnings.filterwarnings("ignore", category=FutureWarning)  # harmless scikit-image notice

GREEN, RED = (0, 200, 0), (0, 0, 255)


def detect(app, matcher, frame):
    """Return [(bbox, roll_no, name, score)] for faces wide enough to trust."""
    results = []
    for f in app.get(frame):
        if f.bbox[2] - f.bbox[0] < config.MIN_FACE_WIDTH:
            continue  # Why: tiny faces give unreliable embeddings
        roll, name, score = matcher.match(f.normed_embedding)
        results.append((f.bbox, roll, name, score))
        print(f"{name:<25} score={score:.2f}")  # use these numbers to tune MATCH_THRESHOLD
    return results


def draw(frame, results, mode):
    for bbox, roll, name, score in results:
        x1, y1, x2, y2 = map(int, bbox)
        color = GREEN if roll else RED
        cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
        cv2.putText(frame, f"{name} {score:.2f}", (x1, y1 - 10 if y1 > 30 else y2 + 25),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2)
    cv2.putText(frame, f"MODE: {mode}  threshold={config.MATCH_THRESHOLD}", (20, 40),
                cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)


def main():
    app = FaceAnalysis(name="buffalo_l", providers=["CPUExecutionProvider"])
    app.prepare(ctx_id=-1, det_size=(640, 640))
    matcher = Matcher()
    cam = CameraReader("cam1", config.CAMERA_URL)
    count, results, mode = 0, [], "ENTRY"
    try:
        while True:
            frame = cam.read()
            if frame is None:
                results = []  # never reuse boxes from a frozen stream
            else:
                count += 1
                if count % config.DETECT_EVERY_N_FRAMES == 0:
                    results = detect(app, matcher, frame)
                draw(frame, results, mode)
                cv2.imshow("Presentify", frame)
            key = cv2.waitKey(30) & 0xFF
            if key in (ord("i"), ord("I")):
                mode = "ENTRY"
            elif key in (ord("o"), ord("O")):
                mode = "EXIT"
            elif key in (ord("q"), ord("Q")):
                break
    finally:
        cam.stop()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()