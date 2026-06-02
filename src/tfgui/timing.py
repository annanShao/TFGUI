from __future__ import annotations
import time
from statistics import mean, median
from typing import Callable

def measure(fn: Callable[[], object], n: int = 5, warmup: int = 1) -> dict:
    for _ in range(warmup):
        fn()
    samples = []
    for _ in range(n):
        t = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - t) * 1000)
    return {
        "n": n,
        "mean_ms": round(mean(samples), 1),
        "p50_ms": round(median(samples), 1),
        "min_ms": round(min(samples), 1),
        "max_ms": round(max(samples), 1),
        "samples_ms": [round(s, 1) for s in samples],
    }
