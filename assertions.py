"""Local acceptance assertions mirroring the public challenge contract."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "backend"))

from app.analytics import compute_funnel, compute_metrics


def run():
    empty = compute_metrics([], [])
    assert empty["unique_visitors"] == 0
    assert empty["conversion_rate"] == 0
    assert compute_funnel([], [])["stages"][-1]["stage"] == "Purchase"
    print("Acceptance assertions passed")


if __name__ == "__main__":
    run()
