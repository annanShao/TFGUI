"""Device-integration tests for SimulatorBackend.

Run with:
    .venv/bin/pytest -m device tests/test_device.py -v

Requires a booted simulator (TFGUI_UDID env var or the default UDID) and — for the
CGEvent injector — the controlling terminal app to hold macOS Accessibility permission.

Note on verifying taps: a "did the screen change after a tap" assertion is inherently
state-dependent on the simulator (e.g. a software keyboard may already be up, and some
RN screens don't dismiss it on a background tap).  These tests therefore verify the
injection *mechanism* is wired and available; the real visual landing is exercised by
the end-to-end loop demo (`scripts/demo_loop.py`).
"""

from __future__ import annotations

import pytest

from tfgui.device.simulator import SimulatorBackend
from tfgui.types import Point

# Phone-number input field center in device pixels (1206×2622)
PHONE_FIELD_PX = Point(603, 1165)


@pytest.mark.device
def test_capture_returns_frame():
    be = SimulatorBackend()
    frame = be.capture()
    assert frame.size_px == (1206, 2622), f"Unexpected size: {frame.size_px}"
    assert len(frame.pixels_png) > 1000, "PNG too small — looks like empty output"
    assert frame.scale == 3.0


@pytest.mark.device
def test_cgevent_injector_active():
    """CGEvent injection is available (Accessibility granted + device screen located
    via AX) and a real tap executes without error.

    If Accessibility permission is missing, ``tap`` transparently falls back to Maestro;
    this test asserts the fast CGEvent path is the active one on a correctly-configured
    machine.
    """
    be = SimulatorBackend()
    be.ensure_foreground()
    be.tap(PHONE_FIELD_PX)  # triggers calibration + a real CGEvent tap
    assert be._cgevent_ok is True, (
        "CGEvent injector not active — either macOS Accessibility permission is missing "
        "for the controlling app, or the Simulator device screen could not be located "
        "via the Accessibility API."
    )
