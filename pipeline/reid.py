from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

import cv2
import numpy as np


@dataclass
class Identity:
    visitor_id: str
    appearance: np.ndarray
    last_seen: datetime
    camera_id: str


class AppearanceReIdentifier:
    def __init__(self, ttl_minutes: int = 15, threshold: float = 0.72):
        self.ttl = timedelta(minutes=ttl_minutes)
        self.threshold = threshold
        self.identities: dict[str, Identity] = {}
        self.track_map: dict[tuple[str, int], str] = {}
        self.sequence = 1

    def identify(self, camera_id: str, track_id: int, appearance: np.ndarray, timestamp: datetime) -> tuple[str, bool]:
        key = (camera_id, track_id)
        if key in self.track_map:
            visitor_id = self.track_map[key]
            self.identities[visitor_id].last_seen = timestamp
            return visitor_id, False
        best_id, best_score = None, -1.0
        for visitor_id, identity in self.identities.items():
            if timestamp - identity.last_seen > self.ttl:
                continue
            score = cv2.compareHist(appearance.astype(np.float32), identity.appearance.astype(np.float32), cv2.HISTCMP_CORREL)
            if score > best_score:
                best_id, best_score = visitor_id, score
        reidentified = best_id is not None and best_score >= self.threshold
        visitor_id = best_id if reidentified else f"VIS_{self.sequence:06d}"
        if not reidentified:
            self.sequence += 1
        self.track_map[key] = visitor_id
        self.identities[visitor_id] = Identity(visitor_id, appearance, timestamp, camera_id)
        return visitor_id, reidentified

