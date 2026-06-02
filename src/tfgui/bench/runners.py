"""Benchmark runners for SimulatorBackend channels."""

from __future__ import annotations

import subprocess
import json as _json

from tfgui.timing import measure
from tfgui.types import Point
from tfgui.axtree import parse_maestro, flatten, dedup, quality_stats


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


def _maestro_hierarchy_raw(udid: str) -> str:
    r = subprocess.run(["maestro", "--device", udid, "hierarchy"],
                       capture_output=True, text=True)
    out = r.stdout
    return out[out.find("{"):] if "{" in out else ""


def bench_maestro_hierarchy(udid: str) -> dict:
    return measure(lambda: subprocess.run(
        ["maestro", "--device", udid, "hierarchy"], capture_output=True, check=False),
        n=5, warmup=1)


def maestro_tree_size(udid: str) -> dict:
    body = _maestro_hierarchy_raw(udid)
    return {"bytes": len(body), "approx_tokens": round(len(body) / 3.5)}


def maestro_ax_quality(udid: str) -> dict:
    body = _maestro_hierarchy_raw(udid)
    tree = parse_maestro(_json.loads(body))
    nodes = flatten(tree)
    stats = quality_stats(nodes)
    stats["after_dedup"] = len(dedup(nodes))
    return stats
