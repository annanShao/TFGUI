from __future__ import annotations
from dataclasses import dataclass
from tfgui.types import Rect

@dataclass
class CoordSpace:
    scale: float
    size_px: tuple[int, int]

    def __post_init__(self):
        w, h = self.size_px
        if w <= 0 or h <= 0:
            raise ValueError(f"size_px must be positive, got {self.size_px}")

    def pt_to_px(self, r: Rect) -> Rect:
        s = self.scale
        return Rect(r.x * s, r.y * s, r.w * s, r.h * s)

    def px_to_norm(self, r: Rect) -> Rect:
        w, h = self.size_px
        return Rect(round(r.x / w * 1000), round(r.y / h * 1000),
                    round(r.w / w * 1000), round(r.h / h * 1000))

    def norm_to_px(self, r: Rect) -> Rect:
        w, h = self.size_px
        return Rect(r.x / 1000 * w, r.y / 1000 * h,
                    r.w / 1000 * w, r.h / 1000 * h)
