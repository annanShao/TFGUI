"""Device-integration tests for SimulatorBackend.

Run with:
    .venv/bin/pytest -m device tests/test_device.py -v

Requires a booted simulator (TFGUI_UDID env var or the default UDID).
"""

from __future__ import annotations

import io
import time

import pytest
from PIL import Image

from tfgui.device.simulator import SimulatorBackend
from tfgui.imaging import changed_ratio
from tfgui.types import Point

# Phone-number input field center in device pixels (1206×2622)
PHONE_FIELD_PX = Point(603, 1165)

# A blank-ish area near the top of the form (to dismiss keyboard if needed)
DISMISS_PX = Point(603, 400)


def _keyboard_visible(be: SimulatorBackend) -> bool:
    """Heuristic: capture and check if bottom 40 % of screen is bright/keyboard-ish."""
    frame = be.capture()
    img = Image.open(io.BytesIO(frame.pixels_png))
    w, h = img.size
    bottom = img.crop((0, int(h * 0.6), w, h))
    import numpy as np
    arr_mean = float(np.asarray(bottom.convert("L")).mean())
    # Keyboard area is noticeably brighter than the dark background (threshold ~40)
    return arr_mean > 40


def _bottom_changed(before_png: bytes, after_png: bytes) -> float:
    before = Image.open(io.BytesIO(before_png))
    after = Image.open(io.BytesIO(after_png))
    bw, bh = before.size
    b2 = before.crop((0, int(bh * 0.6), bw, bh))
    a2 = after.crop((0, int(bh * 0.6), bw, bh))
    return changed_ratio(b2, a2)


# ---------------------------------------------------------------------------
# Step 1 — capture
# ---------------------------------------------------------------------------


@pytest.mark.device
def test_capture_returns_frame():
    be = SimulatorBackend()
    frame = be.capture()
    assert frame.size_px == (1206, 2622), f"Unexpected size: {frame.size_px}"
    assert len(frame.pixels_png) > 1000, "PNG too small — looks like empty output"
    assert frame.scale == 3.0


# ---------------------------------------------------------------------------
# Step 2 — tap (verified by keyboard appearance)
# ---------------------------------------------------------------------------


@pytest.mark.device
def test_tap_lands_on_phone_field():
    """Tap the phone-number input; the keyboard should slide up."""
    be = SimulatorBackend()

    # If keyboard already visible, dismiss it first by tapping a neutral area
    if _keyboard_visible(be):
        be.tap(DISMISS_PX)
        time.sleep(0.8)

    before_png = be.capture().pixels_png
    be.tap(PHONE_FIELD_PX)
    time.sleep(0.8)
    after_png = be.capture().pixels_png

    ratio = _bottom_changed(before_png, after_png)
    print(f"\nbottom-region changed_ratio = {ratio:.4f} (threshold 0.10)")

    if ratio <= 0.1:
        # Retry once — keyboard may already have been partially visible
        be.tap(DISMISS_PX)
        time.sleep(0.6)
        before_png = be.capture().pixels_png
        be.tap(PHONE_FIELD_PX)
        time.sleep(0.8)
        after_png = be.capture().pixels_png
        ratio = _bottom_changed(before_png, after_png)
        print(f"  retry changed_ratio = {ratio:.4f}")

    assert ratio > 0.1, (
        f"Tap did not land (changed_ratio={ratio:.4f} ≤ 0.10). "
        "Keyboard did not appear — check coordinates or Accessibility permission."
    )
