from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np


@dataclass(slots=True)
class Detection:
    bbox: tuple[int, int, int, int]
    confidence: float
    appearance: np.ndarray

    @property
    def center(self) -> tuple[float, float]:
        x1, y1, x2, y2 = self.bbox
        return ((x1 + x2) / 2, (y1 + y2) / 2)


class PersonDetector:
    """YOLOv8 adapter with an offline OpenCV fallback for reviewer machines."""

    def __init__(self, model_name: str = "yolov8n.pt", confidence: float = 0.25):
        self.confidence = confidence
        self.model = None
        try:
            from ultralytics import YOLO
            self.model = YOLO(model_name)  # auto-downloads weights on first call if absent
        except Exception:
            import logging
            logging.getLogger("pipeline.detect").warning(
                "ultralytics not available or model load failed — falling back to OpenCV HOG. "
                "Install ultralytics for accurate detection: pip install ultralytics"
            )
            self.hog = cv2.HOGDescriptor()
            self.hog.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())

    def detect(self, frame: np.ndarray) -> list[Detection]:
        if self.model:
            result = self.model.predict(frame, classes=[0], conf=self.confidence, verbose=False)[0]
            boxes = [
                (tuple(map(int, box.xyxy[0].tolist())), float(box.conf[0]))
                for box in result.boxes
            ]
        else:
            rects, weights = self.hog.detectMultiScale(frame, winStride=(8, 8), padding=(8, 8), scale=1.06)
            boxes = [((x, y, x + w, y + h), min(0.99, max(0.1, float(weight)))) for (x, y, w, h), weight in zip(rects, weights)]
        return [Detection(bbox=bbox, confidence=score, appearance=self._histogram(frame, bbox)) for bbox, score in boxes]

    @staticmethod
    def _histogram(frame: np.ndarray, bbox: tuple[int, int, int, int]) -> np.ndarray:
        x1, y1, x2, y2 = bbox
        crop = frame[max(0, y1):max(y1 + 1, y2), max(0, x1):max(x1 + 1, x2)]
        if crop.size == 0:
            return np.zeros(32, dtype=np.float32)
        hist = cv2.calcHist([cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)], [0], None, [32], [0, 180])
        return cv2.normalize(hist, hist).flatten()
