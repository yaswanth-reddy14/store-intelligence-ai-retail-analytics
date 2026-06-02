# PROMPT:
# Exercise dependency-light tracker, zone, detector histogram, and publisher
# branches without requiring private video redistribution or a model download.
# CHANGES MADE:
# Used synthetic frames and temporary output files for deterministic assertions.

from datetime import datetime, timezone

import numpy as np

from pipeline.detect import Detection, PersonDetector
from pipeline.publisher import Publisher
from pipeline.tracker import ByteTrackLite, iou
from pipeline.zones import ZoneMap


def detection(box=(10, 10, 50, 90)):
    return Detection(box, 0.8, np.ones(32, dtype=np.float32))


def test_tracker_associates_and_expires_tracks():
    assert iou((0, 0, 10, 10), (5, 5, 15, 15)) > 0
    tracker = ByteTrackLite(max_missed=1)
    assert tracker.update([detection()])[0].track_id == 1
    assert tracker.update([detection((11, 10, 51, 90))])[0].track_id == 1
    tracker.update([])
    tracker.update([])
    assert tracker.tracks == {}


def test_zone_lookup_and_threshold_crossing():
    # Camera roles match actual video filenames after the camera_id extraction fix:
    #   CAM_3 (CAM 3 - entry.mp4) = ENTRY, CAM_1/CAM_2 = FLOOR, CAM_5 = BILLING
    zones = ZoneMap("config/store_layout.json", "ST1008")
    assert zones.role("CAM_5") == "BILLING"
    assert zones.locate("CAM_1", (10, 10), (100, 100, 3)) == "MAKEUP"
    # Threshold is on CAM_3 (the actual entry camera).
    assert zones.threshold_direction("CAM_3", [(50, 40), (50, 60)], (100, 100, 3)) == "inbound"
    assert zones.threshold_direction("CAM_3", [(50, 60), (50, 40)], (100, 100, 3)) == "outbound"


def test_histogram_and_publisher_jsonl(tmp_path):
    frame = np.zeros((100, 100, 3), dtype=np.uint8)
    assert PersonDetector._histogram(frame, (0, 0, 50, 50)).shape == (32,)
    output = tmp_path / "events.jsonl"
    publisher = Publisher(output_path=str(output))
    publisher.publish([{"event_id": "one"}])
    assert '"event_id": "one"' in output.read_text()

