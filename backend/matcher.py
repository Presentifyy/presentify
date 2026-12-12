"""Face matching: all templates in one matrix, one dot product per face."""
import json
import os

import numpy as np

import config


class Matcher:
    def __init__(self):
        self.roll_nos, self.names, rows = [], [], []
        meta = {}
        if os.path.exists(config.META_FILE):
            with open(config.META_FILE) as fh:
                meta = json.load(fh)
        for safe_id, info in meta.items():  # safe_id (file name) -> roll_no map
            path = os.path.join(config.EMB_DIR, f"{safe_id}.npz")
            if os.path.exists(path):
                rows.append(np.load(path)["template"])
                self.roll_nos.append(info["roll_no"])
                self.names.append(info["name"])
        self.templates = np.array(rows) if rows else np.zeros((0, 512))
        print(f"[matcher] loaded {len(self.roll_nos)} templates")

    def match(self, emb):
        """Return (roll_no, name, score); roll_no is None for UNKNOWN.
        Why a dot product: embeddings are L2-normalized, so dot = cosine similarity."""
        if len(self.roll_nos) == 0:
            return None, "UNKNOWN", 0.0
        scores = self.templates @ emb
        i = int(np.argmax(scores))
        score = float(scores[i])
        if score >= config.MATCH_THRESHOLD:
            return self.roll_nos[i], self.names[i], score
        return None, "UNKNOWN", score