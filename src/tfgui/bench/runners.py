"""Benchmark runners for SimulatorBackend channels."""

from __future__ import annotations

from tfgui.timing import measure
from tfgui.types import Point


def bench_capture(be) -> dict:
    """Benchmark capture() latency (n=10 shots, 1 warmup).

    Returns a timing dict from ``measure()``.
    """
    return measure(be.capture, n=10, warmup=1)


def bench_tap(be, p: Point) -> dict:
    """Benchmark tap() latency for whatever injector is active (n=8, 1 warmup).

    Parameters
    ----------
    be:
        A ``SimulatorBackend`` instance.
    p:
        Device-pixel tap target.
    """
    return measure(lambda: be.tap(p), n=8, warmup=1)
