from __future__ import annotations
from dataclasses import dataclass, field

@dataclass(frozen=True)
class Point:
    x: float
    y: float

@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    w: float
    h: float
    def center(self) -> Point:
        return Point(self.x + self.w / 2, self.y + self.h / 2)
    def contains(self, p: Point) -> bool:
        return self.x <= p.x <= self.x + self.w and self.y <= p.y <= self.y + self.h

@dataclass
class AXNode:
    role: str = ""
    label: str = ""
    raw_label: str = ""
    value: str = ""
    frame_pt: Rect | None = None
    frame_px: Rect | None = None
    frame_norm: Rect | None = None
    enabled: bool = True
    activation_point_px: Point | None = None
    children: list["AXNode"] = field(default_factory=list)

@dataclass
class Element:
    id: str
    source: str
    role: str
    name: str
    bbox_px: Rect
    bbox_norm: Rect | None = None
    tap_point_px: Point | None = None
    confidence: float = 1.0
    ax_ref: AXNode | None = None

@dataclass
class Frame:
    pixels_png: bytes
    size_px: tuple[int, int]
    scale: float = 3.0
