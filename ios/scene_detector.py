"""Choose a projection using the anchors captured during device calibration."""
import numpy as np
from PIL import Image


class SceneDetector:
    def __init__(self, settings, directory):
        self.regions = settings["anchor_regions"]
        self.required = settings["required"]
        self.threshold = settings["threshold"]
        with np.load(directory / settings["anchors"], allow_pickle=False) as data:
            self.anchors = {name: data[name] for name in data.files}

    @staticmethod
    def match(gray, template, x, y):
        h, w = template.shape
        centered = template - template.mean()
        norm = np.linalg.norm(centered)
        best = -1.0
        for yy in range(max(0, y-4), min(gray.shape[0]-h, y+4)+1):
            for xx in range(max(0, x-4), min(gray.shape[1]-w, x+4)+1):
                patch = gray[yy:yy+h, xx:xx+w]
                patch = patch - patch.mean()
                denom = np.linalg.norm(patch) * norm
                if denom > 1e-6:
                    best = max(best, float(np.sum(patch * centered) / denom))
        return best

    def detect(self, frame):
        gray = np.asarray(Image.fromarray(frame[:, :, ::-1]).convert("L"), dtype=np.float32)
        scores = {scene: [round(self.match(gray, self.anchors[f"{scene}_{i}"], x, y), 3)
                          for i, (x, y, _, _) in enumerate(regions)]
                  for scene, regions in self.regions.items()}
        for scene in ("selection", "battle", "dialog", "map"):
            if sum(s >= self.threshold for s in scores[scene]) >= self.required[scene]:
                return scene, scores
        return "unknown", scores
