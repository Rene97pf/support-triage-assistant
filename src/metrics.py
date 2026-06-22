"""Append-only CSV metrics log, one row per query."""

from __future__ import annotations

import csv
from pathlib import Path

METRICS_PATH = Path(__file__).resolve().parent.parent / "metrics" / "metrics.csv"

FIELDNAMES = [
    "timestamp",
    "question",
    "model",
    "technique",
    "tokens_prompt",
    "tokens_completion",
    "total_tokens",
    "latency_ms",
    "estimated_cost_usd",
    "safety_blocked",
    "safety_reason",
    "status",
]


def log_metrics(row: dict, path: Path = METRICS_PATH) -> None:
    """Append one row to the metrics CSV, creating the file with a header if needed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    file_exists = path.exists() and path.stat().st_size > 0
    with path.open("a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES)
        if not file_exists:
            writer.writeheader()
        writer.writerow({key: row.get(key, "") for key in FIELDNAMES})
