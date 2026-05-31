from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np


class ZoneMap:
    def __init__(self, layout_path: str, store_id: str):
        layout = json.loads(Path(layout_path).read_text(encoding="utf-8"))
        self.store = next(store for store in layout["stores"] if store["store_id"] == store_id)

    def role(self, camera_id: str) -> str:
        return self.store["camera_roles"].get(camera_id, "FLOOR")

    def locate(self, camera_id: str, center: tuple[float, float], frame_shape: tuple[int, ...]) -> str | None:
        height, width = frame_shape[:2]
        point = (center[0] / width, center[1] / height)
        for zone in self.store["zones"]:
            if camera_id not in zone["camera_ids"]:
                continue
            polygon = np.array(zone["polygon"], dtype=np.float32)
            if cv2.pointPolygonTest(polygon, point, False) >= 0:
                return zone["zone_id"]
        return None

    def threshold_direction(self, camera_id: str, history: list[tuple[float, float]], frame_shape: tuple[int, ...]) -> str | None:
        config = self.store.get("camera_thresholds", {}).get(camera_id)
        if not config or len(history) < 2:
            return None
        height, width = frame_shape[:2]
        index, extent = (0, width) if config["axis"] == "x" else (1, height)
        before, after = history[-2][index] / extent, history[-1][index] / extent
        threshold = config["position"]
        if (before - threshold) * (after - threshold) > 0:
            return None
        increasing = after > before
        inbound = increasing if config["inbound"] == "increasing" else not increasing
        return "inbound" if inbound else "outbound"
