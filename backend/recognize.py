"""Live loop. Milestone 1: the live-detection demo moved here from camera_reader.py.
Later milestones add matching, attendance rules and alerts."""
import cv2
from insightface.app import FaceAnalysis

import config
from camera_reader import CameraReader


def draw_faces(frame, faces):
    for f in faces:
        x1, y1, x2, y2 = map(int, f.bbox)
        cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 2)
        ty = y1 - 10 if y1 > 30 else y1 + 30
        cv2.putText(frame, f"{f.det_score * 100:.0f}%", (x1, ty),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)


def main():
    app = FaceAnalysis(name="buffalo_l", providers=["CPUExecutionProvider"])
    app.prepare(ctx_id=-1, det_size=(640, 640))

    cam = CameraReader("cam1", config.CAMERA_URL)
    frame_count, faces, direction = 0, [], "IN"

    try:
        while True:
            frame = cam.read()
            if frame is None:
                faces = []  # Why: never draw boxes from a frozen stream
            else:
                frame_count += 1
                if frame_count % config.DETECT_EVERY_N_FRAMES == 0:
                    faces = app.get(frame)
                    for f in faces:
                        print(f"face width={int(f.bbox[2]-f.bbox[0])}px  "
                              f"det_score={f.det_score:.2f}  emb_shape={f.normed_embedding.shape}")
                draw_faces(frame, faces)
                cv2.putText(frame, f"MODE: {direction}", (20, 40),
                            cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)
                cv2.imshow("camera", frame)

            key = cv2.waitKey(30) & 0xFF
            if key in (ord("i"), ord("I")):
                direction = "IN"
            elif key in (ord("o"), ord("O")):
                direction = "OUT"
            elif key in (ord("q"), ord("Q")):
                break
    finally:
        cam.stop()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()