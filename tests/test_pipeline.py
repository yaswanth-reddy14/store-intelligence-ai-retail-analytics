# PROMPT:
# Generate deterministic pipeline tests for schema generation, group entry,
# camera overlap re-identification, and staff classification behavior.
# CHANGES MADE:
# Kept these as dependency-light unit tests so they run without downloading
# model weights or opening the supplied private CCTV clips.

from datetime import datetime, timezone

import numpy as np

from pipeline.event_generator import EventGenerator
from pipeline.reid import AppearanceReIdentifier
from pipeline.staff_classifier import StaffClassifier

NOW = datetime(2026, 4, 10, 12, 0, tzinfo=timezone.utc)


def test_group_entry_generates_individual_events():
    generator = EventGenerator("ST1008")
    events = []
    for visitor in ("v1", "v2", "v3"):
        events.extend(generator.process("CAM_1", visitor, NOW, "ENTRY", "ENTRY", False, 0.9))
    assert [item["event_type"] for item in events].count("ENTRY") == 3
    assert len({item["event_id"] for item in events}) == len(events)


def test_camera_overlap_reuses_identity():
    reid = AppearanceReIdentifier(threshold=0.7)
    appearance = np.ones(32, dtype=np.float32)
    visitor, reused = reid.identify("CAM_1", 1, appearance, NOW)
    overlapping, reused = reid.identify("CAM_2", 19, appearance, NOW)
    assert visitor == overlapping
    assert reused is True


def test_uniform_color_can_mark_staff():
    classifier = StaffClassifier(staff_hue_ranges=[(95, 135)])
    frame = np.zeros((120, 120, 3), dtype=np.uint8)
    frame[:] = (255, 0, 0)
    staff, score = classifier.classify("employee", frame, (0, 0, 120, 120))
    assert staff is True
    assert score >= 0.35


def test_outbound_threshold_closes_session_and_billing_exit_abandons():
    generator = EventGenerator("ST1008")
    generator.process("CAM_1", "v1", NOW, "ENTRY", "ENTRY", False, 0.9)
    exit_events = generator.process("CAM_1", "v1", NOW, "ENTRY", "ENTRY", False, 0.9, threshold_direction="outbound")
    assert "EXIT" in {item["event_type"] for item in exit_events}
    generator.process("CAM_4", "v2", NOW, "BILLING", "BILLING", False, 0.9, queue_depth=1)
    abandon_events = generator.process("CAM_4", "v2", NOW, None, "BILLING", False, 0.9)
    assert "BILLING_QUEUE_ABANDON" in {item["event_type"] for item in abandon_events}


# ── Re-entry fix tests ────────────────────────────────────────────────────────

def test_reentry_emitted_after_exit_clears_entered_set():
    """After EXIT, the same visitor_id re-entering must produce REENTRY, not silence."""
    generator = EventGenerator("ST1008")
    # First crossing: ENTRY
    generator.process("CAM_1", "v1", NOW, "ENTRY", "ENTRY", False, 0.9)
    assert "v1" in generator.entered
    # Outbound crossing: EXIT — must also clear v1 from entered
    generator.process("CAM_1", "v1", NOW, "ENTRY", "ENTRY", False, 0.9, threshold_direction="outbound")
    assert "v1" not in generator.entered, "EXIT must clear visitor from entered set"
    # Inbound crossing with same visitor_id (reidentified=True): must emit REENTRY
    reentry_events = generator.process("CAM_1", "v1", NOW, "ENTRY", "ENTRY", False, 0.9, reidentified=True)
    event_types = {item["event_type"] for item in reentry_events}
    assert "REENTRY" in event_types, "Re-entering visitor must emit REENTRY after EXIT"
    assert "ENTRY" not in event_types, "Should not emit a second ENTRY for a reidentified visitor"


def test_repeated_exit_does_not_double_fire():
    """Calling EXIT twice for the same session must not produce two EXIT events."""
    generator = EventGenerator("ST1008")
    generator.process("CAM_1", "v1", NOW, "ENTRY", "ENTRY", False, 0.9)
    first = generator.process("CAM_1", "v1", NOW, "ENTRY", "ENTRY", False, 0.9, threshold_direction="outbound")
    second = generator.process("CAM_1", "v1", NOW, "ENTRY", "ENTRY", False, 0.9, threshold_direction="outbound")
    assert sum(1 for ev in first if ev["event_type"] == "EXIT") == 1
    assert all(ev["event_type"] != "EXIT" for ev in second), "Second outbound crossing must not emit EXIT"


# ── Staff flicker fix tests ───────────────────────────────────────────────────

def test_staff_classification_is_sticky_once_confirmed():
    """A visitor flagged as staff must remain staff even if hue score drops below threshold."""
    classifier = StaffClassifier(staff_hue_ranges=[(95, 135)])
    # Frame with blue-green uniform crop → classified as staff
    uniform_frame = np.zeros((120, 120, 3), dtype=np.uint8)
    uniform_frame[:] = (255, 0, 0)  # pure blue in BGR → hue ~120 in HSV
    is_staff, _ = classifier.classify("v1", uniform_frame, (0, 0, 120, 120))
    assert is_staff is True

    # Frame with neutral crop — hue score drops below 0.35
    neutral_frame = np.zeros((120, 120, 3), dtype=np.uint8)
    neutral_frame[:] = (128, 128, 128)  # grey
    is_staff_second, score = classifier.classify("v1", neutral_frame, (0, 0, 120, 120))
    assert is_staff_second is True, "Staff flag must be sticky — cannot flip to False after True"
    assert score == 1.0, "Confirmed staff returns score=1.0"


def test_staff_non_staff_visitor_not_contaminated():
    """A visitor never classified as staff must not be affected by sticky cache."""
    classifier = StaffClassifier(staff_hue_ranges=[(95, 135)])
    # Pure red in BGR → hue ≈ 0 in OpenCV HSV, well outside the staff range 95–135
    red_frame = np.zeros((120, 120, 3), dtype=np.uint8)
    red_frame[:] = (0, 0, 200)
    is_staff, _ = classifier.classify("customer", red_frame, (0, 0, 120, 120))
    assert is_staff is False
    is_staff_again, _ = classifier.classify("customer", red_frame, (0, 0, 120, 120))
    assert is_staff_again is False
