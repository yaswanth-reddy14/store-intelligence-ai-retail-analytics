from __future__ import annotations

from collections import defaultdict

import cv2
import numpy as np


class StaffClassifier:
    """Combines uniform hue and repeated presence; tune hue ranges per store."""

    def __init__(self, staff_hue_ranges: list[tuple[int, int]] | None = None, min_frames: int = 450):
        self.staff_hue_ranges = staff_hue_ranges or [(95, 135)]
        self.min_frames = min_frames
        self.seen_frames: dict[str, int] = defaultdict(int)
        self._confirmed_staff: set[str] = set()  # sticky: once staff, always staff

    def classify(self, visitor_id: str, frame: np.ndarray, bbox: tuple[int, int, int, int]) -> tuple[bool, float]:
        if visitor_id in self._confirmed_staff:
            return True, 1.0
        self.seen_frames[visitor_id] += 1
        x1, y1, x2, y2 = bbox
        crop = frame[max(0, y1):max(y1 + 1, y2), max(0, x1):max(x1 + 1, x2)]
        if crop.size == 0:
            return False, 0.0
        hue = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)[:, :, 0]
        uniform_score = max(float(((hue >= low) & (hue <= high)).mean()) for low, high in self.staff_hue_ranges)
        long_presence = self.seen_frames[visitor_id] >= self.min_frames
        is_staff = uniform_score >= 0.35 or long_presence
        if is_staff:
            self._confirmed_staff.add(visitor_id)
        return is_staff, max(uniform_score, 0.85 if long_presence else 0.0)

