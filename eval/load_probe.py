"""Latency and throughput probe for POST /api/v1/usage/batches under a declared workload.

Declared workload: BATCHES batches of EVENTS_PER_BATCH metered events each, sent with CONCURRENCY in-flight
requests against a running API. Every batch uses fresh event IDs, so every event is a new fact (the worst case
for writes; a replayed batch is cheaper). Results are written to eval/results.json.

Usage (API running, producer key in the environment; the key is never written to the results file):
  P45_PRODUCER_KEY=... python eval/load_probe.py --base http://127.0.0.1:8245 --batches 200
"""

import argparse
import asyncio
import json
import os
import statistics
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

import httpx

EVENTS_PER_BATCH = 10
CONCURRENCY = 8
RESULTS = Path(__file__).resolve().parent / "results.json"


def batch_body(batch_index: int) -> dict:
    stamp = datetime.now(UTC).isoformat()
    events = []
    for i in range(EVENTS_PER_BATCH):
        meter = ("input_tokens", "output_tokens", "tool_calls", "compute_seconds")[i % 4]
        event = {
            "event_id": f"probe-{uuid.uuid4().hex[:12]}-{batch_index}-{i}",
            "agent_id": ("planner", "writer")[i % 2], "task_id": "t-probe", "feature": "chat",
            "meter": meter, "quantity": str(100 + i), "occurred_at": stamp,
        }
        if meter in ("input_tokens", "output_tokens"):
            event["model"] = "fixture-large"
        events.append(event)
    return {"events": events}


def percentile(sorted_values: list[float], fraction: float) -> float:
    index = min(len(sorted_values) - 1, max(0, round(fraction * (len(sorted_values) - 1))))
    return sorted_values[index]


async def run(base: str, key: str, batches: int) -> dict:
    latencies: list[float] = []
    statuses: dict[str, int] = {}
    gate = asyncio.Semaphore(CONCURRENCY)
    async with httpx.AsyncClient(base_url=base, timeout=15, headers={"X-API-Key": key}) as client:

        async def one(index: int) -> None:
            async with gate:
                started = time.perf_counter()
                response = await client.post("/api/v1/usage/batches", json=batch_body(index))
                latencies.append((time.perf_counter() - started) * 1000)
                statuses[str(response.status_code)] = statuses.get(str(response.status_code), 0) + 1

        started = time.perf_counter()
        await asyncio.gather(*(one(i) for i in range(batches)))
        elapsed = time.perf_counter() - started
    ordered = sorted(latencies)
    return {
        "workload": {"batches": batches, "events_per_batch": EVENTS_PER_BATCH, "concurrency": CONCURRENCY,
                     "new_events": batches * EVENTS_PER_BATCH},
        "status_counts": statuses,
        "latency_ms": {"p50": round(percentile(ordered, 0.50), 1), "p95": round(percentile(ordered, 0.95), 1),
                       "p99": round(percentile(ordered, 0.99), 1), "mean": round(statistics.fmean(ordered), 1)},
        "throughput_batches_per_s": round(batches / elapsed, 1),
        "throughput_events_per_s": round(batches * EVENTS_PER_BATCH / elapsed, 1),
        "environment": "local macOS, native uvicorn (1 worker), PostgreSQL 17 native, fixture prices",
        "measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8245")
    parser.add_argument("--batches", type=int, default=200)
    args = parser.parse_args()
    key = os.environ.get("P45_PRODUCER_KEY", "")
    if not key:
        raise SystemExit("Set P45_PRODUCER_KEY in the environment")
    result = asyncio.run(run(args.base, key, args.batches))
    RESULTS.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
