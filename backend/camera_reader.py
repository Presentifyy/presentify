import os
import threading
import time

import cv2

os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = "rtsp_transport;tcp"  # stabler RTSP

STALE_SECONDS = 2.0  # a frame older than this is treated as "no frame"


class CameraReader:
    """Reads a camera stream in a background thread and keeps only the newest frame."""

    def __init__(self, camera_id, url):
        # Why: "0", "1"... means a webcam plugged into this computer (OpenCV wants an int);
        # anything else is a stream URL such as a phone's http://<ip>:8080/video.
        url = str(url).strip()
        self.camera_id, self.url = camera_id, int(url) if url.isdigit() else url
        self.frame, self.lock, self.running = None, threading.Lock(), True
        self.last_frame_time = 0.0  # monotonic time of the newest frame
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while self.running:
            cap = cv2.VideoCapture(self.url)
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            while self.running and cap.isOpened():
                ok, f = cap.read()
                if not ok:
                    break                      # stream dropped, reconnect
                with self.lock:
                    self.frame = f             # keep only the newest frame
                    self.last_frame_time = time.monotonic()
            cap.release()
            time.sleep(2)                      # wait, then auto-reconnect

    def read(self):
        # Why: if the stream froze, an old frame would make us log people who already left.
        with self.lock:
            if self.frame is None:
                return None
            if time.monotonic() - self.last_frame_time > STALE_SECONDS:
                return None
            return self.frame.copy()

    def stop(self):
        self.running = False