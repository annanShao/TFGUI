"""End-to-end vision fast-loop demo (M1).

观测 → 理解 → 定位 → 操作 → 验证 in one real loop on the iOS Simulator,
with a per-stage latency breakdown.

Demonstrates the M1 thesis: a screenshot + local grounder + CGEvent tap loop is
dramatically faster than Maestro's ~4.5s-per-step accessibility channel.

The demo goes to the springboard home, then drives the loop to LAUNCH an app by
locating its icon visually and tapping it (an unambiguous, app-independent change).

Run:  .venv/bin/python scripts/demo_loop.py
"""

from __future__ import annotations

import io
import subprocess
import sys
import time

from PIL import Image

sys.path.insert(0, "src")
from tfgui.device.simulator import SimulatorBackend  # noqa: E402
from tfgui.grounding.parse import parse_point  # noqa: E402
from tfgui.grounding.service import GrounderService  # noqa: E402
from tfgui.imaging import changed_ratio  # noqa: E402
from tfgui.types import Point  # noqa: E402

DEVICE_W, DEVICE_H = 1206, 2622
DOWNSCALE_LONG = 1024
TARGET = "the TitanLog Dev app icon (a black rounded-square icon with a bright green lightning bolt)"


def _go_home(be: SimulatorBackend) -> None:
    be.ensure_foreground()
    time.sleep(0.3)
    subprocess.run(
        ["osascript", "-e",
         'tell application "System Events" to keystroke "h" using {command down, shift down}'],
        capture_output=True,
    )
    time.sleep(1.2)


def _downscale(png: bytes) -> tuple[str, float]:
    """Save a long-side-1024 copy; return (path, scale_back_factor)."""
    img = Image.open(io.BytesIO(png))
    w, h = img.size
    f = DOWNSCALE_LONG / max(w, h)
    small = img.resize((round(w * f), round(h * f)), Image.BILINEAR)
    path = "/tmp/demo_down.png"
    small.convert("RGB").save(path)
    return path, (w / small.size[0])  # device_px = small_px * factor


def main() -> None:
    be = SimulatorBackend()

    print("加载本地 grounder (Qwen2.5-VL-7B-4bit)...")
    t = time.perf_counter()
    g = GrounderService("mlx-community/Qwen2.5-VL-7B-Instruct-4bit")
    print(f"  模型加载: {time.perf_counter() - t:.1f}s (一次性)")

    print("回主屏...")
    _go_home(be)
    be.ensure_foreground()

    timings: dict[str, float] = {}

    # ---- OBSERVE ----
    t = time.perf_counter()
    before = be.capture()
    timings["观测·截图"] = (time.perf_counter() - t) * 1000

    # ---- UNDERSTAND (downscale) + LOCATE ----
    t = time.perf_counter()
    down_path, back = _downscale(before.pixels_png)
    res = g.locate(down_path, TARGET, (DOWNSCALE_LONG, DOWNSCALE_LONG))
    timings["定位·grounder(降分辨率)"] = (time.perf_counter() - t) * 1000
    if res["point"] is None:
        print(f"  grounder 未返回坐标: {res['raw']!r}")
        return
    dev = Point(round(res["point"][0] * back), round(res["point"][1] * back))
    print(f"  grounder 原始: {res['raw']!r}")
    print(f"  → 设备像素目标: ({dev.x}, {dev.y})")

    # ---- ACT ----
    t = time.perf_counter()
    be.tap(dev)
    timings["操作·CGEvent tap"] = (time.perf_counter() - t) * 1000

    # ---- VERIFY ----
    time.sleep(1.5)
    t = time.perf_counter()
    after = be.capture()
    cr = changed_ratio(
        Image.open(io.BytesIO(before.pixels_png)),
        Image.open(io.BytesIO(after.pixels_png)),
    )
    timings["验证·截图+diff"] = (time.perf_counter() - t) * 1000
    Image.open(io.BytesIO(after.pixels_png)).save("/tmp/demo_after.png")

    # ---- report ----
    print("\n===== 单步视觉快循环 延迟分解 =====")
    total = 0.0
    for k, v in timings.items():
        print(f"  {k:28s} {v:7.1f} ms")
        total += v
    print(f"  {'合计(不含模型加载)':28s} {total:7.1f} ms")
    print(f"\n动作落地 changed_ratio = {cr:.3f}  ({'✓ 屏幕已变化(app启动)' if cr > 0.1 else '✗ 无明显变化'})")
    print("对照: Maestro 单步仅 AX dump 就 ~4500 ms")


if __name__ == "__main__":
    main()
