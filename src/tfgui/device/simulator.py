"""SimulatorBackend — screenshot capture + tap injection for iOS Simulator.

Tap strategy:
  1. Try CGEvent (fast, ~ms) injected into the Simulator window via macOS
     Accessibility/Quartz.  Requires the terminal process to have macOS
     Accessibility permission.  Calibrated on first tap_cgevent call.
  2. Fallback: Maestro coordinate tap (slower, ~hundreds of ms, always works).
"""

from __future__ import annotations

import io
import logging
import os
import subprocess
import tempfile
import time
from pathlib import Path

from PIL import Image

from tfgui.types import Frame, Point

log = logging.getLogger(__name__)

_DEFAULT_UDID = "D0B71B33-9506-4D9A-BCC5-DDAD6EDAEADA"
_DEVICE_W_PX = 1206
_DEVICE_H_PX = 2622
_SCALE = 3.0
_TITLEBAR_H_PT = 28  # macOS window title-bar height in screen points


class SimulatorBackend:
    """Capture + inject backend for an iOS Simulator instance.

    Parameters
    ----------
    udid:
        Simulator UDID.  Defaults to env var ``TFGUI_UDID`` or the
        hard-coded development device.
    """

    def __init__(self, udid: str | None = None) -> None:
        self.udid: str = udid or os.environ.get("TFGUI_UDID", _DEFAULT_UDID)
        # None = not yet tested; True = works; False = needs Accessibility permission
        self._cgevent_ok: bool | None = None

    # ------------------------------------------------------------------
    # capture
    # ------------------------------------------------------------------

    def capture(self) -> Frame:
        """Capture the simulator screen via ``xcrun simctl io screenshot``."""
        result = subprocess.run(
            ["xcrun", "simctl", "io", self.udid, "screenshot", "-"],
            capture_output=True,
            check=True,
        )
        png = result.stdout
        img = Image.open(io.BytesIO(png))
        return Frame(pixels_png=png, size_px=img.size, scale=_SCALE)

    # ------------------------------------------------------------------
    # tap — public entry point
    # ------------------------------------------------------------------

    def tap(self, p: Point) -> None:
        """Tap at *p* (device pixels).  Uses CGEvent if available, else Maestro."""
        if self._cgevent_ok is None:
            self._calibrate_cgevent()

        if self._cgevent_ok:
            self._tap_cgevent(p)
        else:
            self._tap_maestro(p)

    # ------------------------------------------------------------------
    # injector A — CGEvent into Simulator window
    # ------------------------------------------------------------------

    def _device_screen_rect(self) -> tuple[float, float, float, float] | None:
        """Return (x, y, w, h) in screen points of the DEVICE SCREEN inside the
        Simulator window, via the macOS Accessibility API.

        This is exact — no title-bar/letterbox guessing.  The device screen is the
        Simulator-window descendant (an ``AXGroup``) whose aspect ratio matches the
        device's (1206:2622).  Requires the controlling app (terminal) to have macOS
        Accessibility permission.
        """
        try:
            import Quartz  # type: ignore[import]
            from ApplicationServices import (  # type: ignore[import]
                AXUIElementCopyAttributeValue,
                AXUIElementCreateApplication,
                AXValueGetValue,
            )
        except ImportError:
            log.warning("pyobjc Quartz/ApplicationServices missing; CGEvent unavailable.")
            return None

        wl = Quartz.CGWindowListCopyWindowInfo(
            Quartz.kCGWindowListOptionOnScreenOnly
            | Quartz.kCGWindowListExcludeDesktopElements,
            Quartz.kCGNullWindowID,
        )
        pid = None
        best_area = -1.0
        for info in wl:
            if info.get("kCGWindowOwnerName") != "Simulator":
                continue
            b = info.get("kCGWindowBounds")
            if b and b["Width"] * b["Height"] > best_area:
                best_area = b["Width"] * b["Height"]
                pid = info.get("kCGWindowOwnerPID")
        if pid is None:
            log.warning("Simulator window not found.")
            return None

        app = AXUIElementCreateApplication(pid)

        def _attr(el, name):
            err, val = AXUIElementCopyAttributeValue(el, name, None)
            return val if err == 0 else None

        def _rect(el):
            pos, size = _attr(el, "AXPosition"), _attr(el, "AXSize")
            if pos is None or size is None:
                return None
            ok1, p = AXValueGetValue(pos, 1, None)  # 1 = kAXValueCGPointType
            ok2, s = AXValueGetValue(size, 2, None)  # 2 = kAXValueCGSizeType
            return (p.x, p.y, s.width, s.height) if (ok1 and ok2) else None

        target_aspect = _DEVICE_W_PX / _DEVICE_H_PX
        best = None
        best_d = 1e9

        def _walk(el):
            nonlocal best, best_d
            r = _rect(el)
            if r and r[2] > 100 and r[3] > 100 and _attr(el, "AXRole") == "AXGroup":
                asp = r[2] / r[3] if r[3] else 0
                d = abs(asp - target_aspect)
                if d < best_d:
                    best_d, best = d, r
            for c in _attr(el, "AXChildren") or []:
                _walk(c)

        for w in _attr(app, "AXWindows") or []:
            _walk(w)
        if best is None or best_d > 0.05:
            log.warning("Device screen AXGroup not found (best_d=%.3f).", best_d)
            return None
        return best

    def _tap_cgevent(self, p: Point) -> None:
        """Post a left-click CGEvent at the screen position corresponding to *p*
        (device pixels), using the exact AX device-screen rect."""
        import Quartz  # type: ignore[import]

        rect = self._device_screen_rect()
        if rect is None:
            raise RuntimeError("Cannot locate device screen for CGEvent tap.")

        x0, y0, w, h = rect
        screen_x = x0 + p.x * (w / _DEVICE_W_PX)
        screen_y = y0 + p.y * (h / _DEVICE_H_PX)
        loc = Quartz.CGPoint(screen_x, screen_y)

        # A mouse-MOVE before the click is REQUIRED for the Simulator to register a
        # synthetic tap (verified empirically on macOS 26 — move+down+up lands,
        # down+up alone is silently dropped).
        ev_move = Quartz.CGEventCreateMouseEvent(
            None, Quartz.kCGEventMouseMoved, loc, Quartz.kCGMouseButtonLeft
        )
        ev_down = Quartz.CGEventCreateMouseEvent(
            None, Quartz.kCGEventLeftMouseDown, loc, Quartz.kCGMouseButtonLeft
        )
        ev_up = Quartz.CGEventCreateMouseEvent(
            None, Quartz.kCGEventLeftMouseUp, loc, Quartz.kCGMouseButtonLeft
        )
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev_move)
        time.sleep(0.03)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev_down)
        time.sleep(0.06)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev_up)

    def ensure_foreground(self) -> None:
        """Bring the Simulator window to the front (required before CGEvent taps)."""
        subprocess.run(
            ["osascript", "-e", 'tell application "Simulator" to activate'],
            capture_output=True,
        )

    def _calibrate_cgevent(self) -> None:
        """Decide whether CGEvent injection is usable, WITHOUT depending on screen
        content: the controlling app must have macOS Accessibility permission
        (``AXIsProcessTrusted``) and the device screen must be locatable via AX.
        """
        try:
            from ApplicationServices import AXIsProcessTrusted  # type: ignore[import]
        except ImportError:
            log.warning("ApplicationServices missing; CGEvent unavailable, using Maestro.")
            self._cgevent_ok = False
            return

        trusted = bool(AXIsProcessTrusted())
        rect = self._device_screen_rect()
        self._cgevent_ok = trusted and rect is not None
        if self._cgevent_ok:
            self.ensure_foreground()
            log.info("CGEvent injector ready (trusted + device screen %s).", rect)
        else:
            log.warning(
                "CGEvent unavailable (trusted=%s, device_screen_found=%s); using Maestro.",
                trusted,
                rect is not None,
            )

    # ------------------------------------------------------------------
    # injector B — Maestro coordinate tap (proven to work)
    # ------------------------------------------------------------------

    def _tap_maestro(self, p: Point) -> None:
        """Tap via Maestro using percentage-based coordinates."""
        # Maestro 2.x only accepts integer percentages (not float)
        px_pct = round(p.x / _DEVICE_W_PX * 100)
        py_pct = round(p.y / _DEVICE_H_PX * 100)
        flow = (
            f"appId: any\n"
            f"---\n"
            f"- tapOn:\n"
            f'    point: "{px_pct}%,{py_pct}%"\n'
        )
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".yaml", delete=False, prefix="tfgui_tap_"
        ) as f:
            f.write(flow)
            tmp_path = Path(f.name)
        try:
            subprocess.run(
                ["maestro", "--device", self.udid, "test", str(tmp_path)],
                capture_output=True,
                check=True,
            )
        finally:
            tmp_path.unlink(missing_ok=True)

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------

    def force_maestro(self) -> None:
        """Bypass calibration and always use Maestro.  Useful for testing."""
        self._cgevent_ok = False

    def force_cgevent(self) -> None:
        """Force CGEvent (skip calibration).  Only call if you know it works."""
        self._cgevent_ok = True
