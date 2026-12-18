"""Deterministic microbenchmark for the bounded risk-signal evaluator."""

from __future__ import annotations

import argparse
import gc
import json
import statistics
import time
import tracemalloc
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID, uuid5

from app.services.risk_signals import evaluate_risk_signals

NAMESPACE = UUID("8ef0c83d-a72d-4ed1-a923-49219d04b0e8")


@dataclass(frozen=True)
class SyntheticTransaction:
    id: UUID
    posted_at: date
    merchant: str
    amount: Decimal
    currency: str


def make_transactions(count: int) -> list[SyntheticTransaction]:
    start = date(2025, 1, 1)
    return [
        SyntheticTransaction(
            id=uuid5(NAMESPACE, f"transaction-{index}"),
            posted_at=start + timedelta(days=index % 365),
            merchant=f"  Vendor   {index % 250} ",
            amount=Decimal(-((index % 97) + 1)),
            currency=(" eur ", "USD", "gbp")[index % 3],
        )
        for index in range(count)
    ]


def benchmark(count: int, iterations: int) -> dict[str, float | int]:
    rows = make_transactions(count)
    evaluate_risk_signals(rows)

    durations = []
    gc.disable()
    try:
        for _ in range(iterations):
            started = time.perf_counter()
            evaluate_risk_signals(rows)
            durations.append(time.perf_counter() - started)
    finally:
        gc.enable()

    tracemalloc.start()
    signals = evaluate_risk_signals(rows)
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return {
        "records": count,
        "signals": len(signals),
        "iterations": iterations,
        "median_ms": statistics.median(durations) * 1000,
        "min_ms": min(durations) * 1000,
        "peak_mib": peak_bytes / (1024 * 1024),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--records", type=int, default=5_000)
    parser.add_argument("--iterations", type=int, default=15)
    args = parser.parse_args()
    print(json.dumps(benchmark(args.records, args.iterations), indent=2, sort_keys=True))
