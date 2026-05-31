from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .detect import Detection


def iou(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    x1, y1, x2, y2 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    inter = max(0, x2 - x1) * max(0, y2 - y1)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union else 0.0


@dataclass
class Track:
    track_id: int
    bbox: tuple[int, int, int, int]
    appearance: np.ndarray
    confidence: float
    missed: int = 0
    age: int = 1
    history: list[tuple[float, float]] = field(default_factory=list)

    def update(self, detection: Detection) -> None:
        self.bbox, self.appearance, self.confidence = detection.bbox, detection.appearance, detection.confidence
        self.missed = 0
        self.age += 1
        self.history.append(detection.center)
        self.history = self.history[-30:]


class ByteTrackLite:
    """IoU association inspired by ByteTrack, including low-score detections."""

    def __init__(self, match_threshold: float = 0.25, max_missed: int = 20):
        self.match_threshold, self.max_missed = match_threshold, max_missed
        self.tracks: dict[int, Track] = {}
        self.next_id = 1

    def update(self, detections: list[Detection]) -> list[Track]:
        remaining = set(range(len(detections)))
        for track in list(self.tracks.values()):
            choices = [(iou(track.bbox, detections[index].bbox), index) for index in remaining]
            score, index = max(choices, default=(0.0, -1))
            if score >= self.match_threshold:
                track.update(detections[index])
                remaining.remove(index)
            else:
                track.missed += 1
        for track_id in [key for key, track in self.tracks.items() if track.missed > self.max_missed]:
            del self.tracks[track_id]
        for index in remaining:
            detection = detections[index]
            track = Track(self.next_id, detection.bbox, detection.appearance, detection.confidence, history=[detection.center])
            self.tracks[self.next_id] = track
            self.next_id += 1
        return [track for track in self.tracks.values() if track.missed == 0]

