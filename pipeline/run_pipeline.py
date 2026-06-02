from __future__ import annotations

import argparse
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import cv2

from .detect import PersonDetector
from .event_generator import EventGenerator
from .publisher import Publisher
from .reid import AppearanceReIdentifier
from .staff_classifier import StaffClassifier
from .tracker import ByteTrackLite
from .zones import ZoneMap


def run(args) -> None:
    detector, reid, staff = PersonDetector(args.model), AppearanceReIdentifier(), StaffClassifier()
    zones, generator = ZoneMap(args.layout, args.store_id), EventGenerator(args.store_id)
    publisher = Publisher(args.api_url, args.output)
    started_at = datetime.fromisoformat(args.started_at.replace("Z", "+00:00")).astimezone(timezone.utc)
    for path in args.videos:
        stem = Path(path).stem
        # "CAM 3 - entry" → CAM_3; "entry 1" → CAM_ENTRY_1; "billing_area" → CAM_BILLING_AREA
        _cam_num = re.match(r"cam\s+(\d+)", stem, re.IGNORECASE)
        if _cam_num:
            camera_id = f"CAM_{_cam_num.group(1)}"
        else:
            safe = re.sub(r"[^a-zA-Z0-9]+", "_", stem).strip("_").upper()
            camera_id = f"CAM_{safe}"
        tracker, capture = ByteTrackLite(), cv2.VideoCapture(path)
        fps = capture.get(cv2.CAP_PROP_FPS) or 15
        frame_number = 0
        while True:
            ok, frame = capture.read()
            if not ok:
                break
            if frame_number % args.frame_stride:
                frame_number += 1
                continue
            timestamp = started_at + timedelta(seconds=frame_number / fps)
            tracks = tracker.update(detector.detect(frame))
            queue_depth = len(tracks) if zones.role(camera_id) == "BILLING" else 0
            for track in tracks:
                visitor_id, reused = reid.identify(camera_id, track.track_id, track.appearance, timestamp)
                is_staff, _ = staff.classify(visitor_id, frame, track.bbox)
                zone_id = zones.locate(camera_id, track.history[-1], frame.shape)
                direction = zones.threshold_direction(camera_id, track.history, frame.shape)
                publisher.publish(generator.process(camera_id, visitor_id, timestamp, zone_id, zones.role(camera_id), is_staff, track.confidence, reused, queue_depth, direction))
            frame_number += 1
        capture.release()
    publisher.flush()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Process store CCTV clips into behavioural events.")
    parser.add_argument("videos", nargs="+")
    parser.add_argument("--layout", default="config/store_layout.json")
    parser.add_argument("--store-id", default="ST1008")
    parser.add_argument("--started-at", default="2026-04-10T12:00:00Z")
    parser.add_argument("--model", default="yolov8n.pt")
    parser.add_argument("--frame-stride", type=int, default=15)
    parser.add_argument("--output", default="events.jsonl")
    parser.add_argument("--api-url")
    run(parser.parse_args())
