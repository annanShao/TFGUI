from __future__ import annotations
from typing import Protocol
from tfgui.types import Frame, Point


class DeviceBackend(Protocol):
    """Minimal interface every device/simulator backend must satisfy."""

    def capture(self) -> Frame:
        """Capture the current screen and return a Frame."""
        ...

    def tap(self, p: Point) -> None:
        """Tap at *p* (device pixels, 0..width x 0..height)."""
        ...
