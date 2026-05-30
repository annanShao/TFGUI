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

    def _get_simulator_window_rect(self) -> tuple[float, float, float, float] | None:
        """Return (x, y, w, h) in screen points of the Simulator window, or None."""
        try:
            import Quartz  # type: ignore[import]
        except ImportError:
            log.warning("pyobjc-framework-Quartz not installed; CGEvent unavailable.")
            return None

        window_list = Quartz.CGWindowListCopyWindowInfo(
            Quartz.kCGWindowListOptionOnScreenOnly
            | Quartz.kCGWindowListExcludeDesktopElements,
            Quartz.kCGNullWindowID,
        )
        best: dict | None = None
        best_area = -1.0
        for info in window_list:
            if info.get("kCGWindowOwnerName") != "Simulator":
                continue
            bounds = info.get("kCGWindowBounds")
            if bounds is None:
                continue
            area = bounds["Width"] * bounds["Height"]
            if area > best_area:
                best_area = area
                best = bounds

        if best is None:
            log.warning("Simulator window not found in window list.")
            return None

        return (
            float(best["X"]),
            float(best["Y"]),
            float(best["Width"]),
            float(best["Height"]),
        )

    def _tap_cgevent(self, p: Point) -> None:
        """Post a left-click CGEvent at the screen position corresponding to *p*."""
        import Quartz  # type: ignore[import]

        rect = self._get_simulator_window_rect()
        if rect is None:
            raise RuntimeError("Cannot locate Simulator window for CGEvent tap.")

        win_x, win_y, win_w, win_h = rect
        content_x = win_x
        content_y = win_y + _TITLEBAR_H_PT
        content_w = win_w
        content_h = win_h - _TITLEBAR_H_PT

        sx = content_w / _DEVICE_W_PX
        sy = content_h / _DEVICE_H_PX

        screen_x = content_x + p.x * sx
        screen_y = content_y + p.y * sy
        loc = Quartz.CGPoint(screen_x, screen_y)

        ev_down = Quartz.CGEventCreateMouseEvent(
            None,
            Quartz.kCGEventLeftMouseDown,
            loc,
            Quartz.kCGMouseButtonLeft,
        )
        ev_up = Quartz.CGEventCreateMouseEvent(
            None,
            Quartz.kCGEventLeftMouseUp,
            loc,
            Quartz.kCGMouseButtonLeft,
        )
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev_down)
        time.sleep(0.05)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev_up)

    def _calibrate_cgevent(self) -> None:
        """Test CGEvent by firing a tap and checking if the screen changed."""
        # Bring Simulator to front first (required for CGEvent to land)
        subprocess.run(
            ["osascript", "-e", 'tell application "Simulator" to activate'],
            capture_output=True,
        )
        time.sleep(0.3)

        try:
            before = Image.open(io.BytesIO(self.capture().pixels_png))
            # Tap a known-interactive point: phone field
            test_point = Point(_DEVICE_W_PX // 2, 1165)
            self._tap_cgevent(test_point)
            time.sleep(0.8)
            after = Image.open(io.BytesIO(self.capture().pixels_png))

            bw, bh = before.size
            b2 = before.crop((0, int(bh * 0.6), bw, bh))
            a2 = after.crop((0, int(bh * 0.6), bw, bh))

            from tfgui.imaging import changed_ratio

            ratio = changed_ratio(b2, a2)
            if ratio > 0.1:
                log.info("CGEvent calibration: OK (changed_ratio=%.3f)", ratio)
                self._cgevent_ok = True
            else:
                log.warning(
                    "CGEvent calibration: tap did not register (changed_ratio=%.3f). "
                    "Terminal may lack macOS Accessibility permission. "
                    "Falling back to Maestro.",
                    ratio,
                )
                self._cgevent_ok = False
                # Dismiss keyboard if it accidentally appeared slightly
        except Exception as exc:
            log.warning("CGEvent calibration failed (%s); using Maestro.", exc)
            self._cgevent_ok = False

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
