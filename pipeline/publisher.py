from __future__ import annotations

import json
import logging
import os
from pathlib import Path

import requests

logger = logging.getLogger("pipeline.publisher")


class Publisher:
    def __init__(self, api_url: str | None = None, output_path: str = "events.jsonl", batch_size: int = 100):
        self.api_url, self.output_path, self.batch_size = api_url, Path(output_path), batch_size
        self.buffer: list[dict] = []

    def publish(self, events: list[dict]) -> None:
        if not events:
            return
        with self.output_path.open("a", encoding="utf-8") as handle:
            for event in events:
                handle.write(json.dumps(event) + "\n")
        self.buffer.extend(events)
        if self.api_url and len(self.buffer) >= self.batch_size:
            self.flush()

    def flush(self) -> None:
        if not (self.api_url and self.buffer):
            self.buffer.clear()
            return
        try:
            response = requests.post(
                f"{self.api_url.rstrip('/')}/events/ingest",
                json={"events": self.buffer},
                headers={"X-Ingest-Key": os.getenv("INGEST_API_KEY", "")},
                timeout=30,
                allow_redirects=False,
            )
            response.raise_for_status()
        except requests.RequestException as exc:
            logger.warning("API ingest failed — events written to JSONL only: %s", exc)
        finally:
            self.buffer.clear()

