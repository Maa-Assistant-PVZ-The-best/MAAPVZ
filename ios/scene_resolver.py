import time
import numpy as np
from PIL import Image

from scene_detector import SceneDetector


class SceneResolver:

    def __init__(self, settings, directory):
        self.detector = SceneDetector(settings, directory)
        self.hold_seconds = settings["hold_seconds"]
        self.mode = "dialog"
        self.last_seen = 0
        self.has_map = "map" in settings["regions"]

        self.markers = {}

        for mode in ("map_menu", "preview", "setup", "artifact"):
            marker = settings.get(mode + "_anchor")

            if marker:
                self.markers[mode] = (
                    marker["rect"],
                    np.asarray(
                        Image.open(
                            directory / marker["file"]
                        ).convert("RGB"),
                        dtype=np.int16
                    )
                )

    def matches_marker(self, frame, mode):
        if mode not in self.markers:
            return False

        (x, y, w, h), anchor = self.markers[mode]

        # iOS artifact popup: tolerate compression/brightness and small offsets.
        if mode == "artifact":
            margin = 4
            x0, y0 = max(0, x - margin), max(0, y - margin)
            x1 = min(frame.shape[1], x + w + margin)
            y1 = min(frame.shape[0], y + h + margin)
            sample = frame[y0:y1, x0:x1, :3]
            if sample.shape[0] < h or sample.shape[1] < w:
                return False
            gray = np.asarray(
                Image.fromarray(sample[:, :, ::-1]).convert("L"),
                dtype=np.float32,
            )
            template = np.asarray(
                Image.fromarray(anchor.astype(np.uint8)).convert("L"),
                dtype=np.float32,
            )
            return SceneDetector.match(gray, template, x - x0, y - y0) >= 0.94

        patch = frame[y:y+h, x:x+w, :3].astype(np.int16)

        if patch.shape != anchor.shape:
            return False

        for sample in (patch, patch[:, :, ::-1]):
            diff = np.abs(sample - anchor)

            if np.mean(diff.max(axis=2) <= 12) >= 0.9:
                return True

        return False

    def is_map_menu(self, frame):
        return self.matches_marker(frame, "map_menu")

    def resolve(self, frame):
        scene, scores = self.detector.detect(frame)
        now = time.monotonic()

        if self.matches_marker(frame, "artifact"):
            self.mode = "artifact"
            self.last_seen = now

        elif self.matches_marker(frame, "setup"):
            self.mode = "setup"
            self.last_seen = now

        elif scene == "selection":
            self.mode = "selection"
            self.last_seen = now

        elif scene == "battle":
            self.mode = "battle"
            self.last_seen = now

        elif self.matches_marker(frame, "preview"):
            self.mode = "preview"
            self.last_seen = now

        elif self.is_map_menu(frame):
            self.mode = "map_menu"

        elif scene == "map":
            self.mode = "map" if self.has_map else "dialog"

        elif scene == "dialog":
            self.mode = "dialog"

        elif scores["battle"][0] >= self.detector.threshold:
            self.mode = "battle"
            self.last_seen = now

        elif (
            self.mode in ("map", "map_menu", "preview", "setup", "artifact")
            or now - self.last_seen > self.hold_seconds
        ):
            self.mode = "dialog"

        return self.mode
