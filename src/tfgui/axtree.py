from __future__ import annotations
import re
from tfgui.types import AXNode, Rect

_BOUNDS = re.compile(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]")

def _parse_bounds(s: str) -> Rect | None:
    m = _BOUNDS.match(s or "")
    if not m:
        return None
    x1, y1, x2, y2 = map(int, m.groups())
    return Rect(x1, y1, x2 - x1, y2 - y1)

def parse_maestro(node: dict, depth: int = 0) -> AXNode:
    a = node.get("attributes", {})
    label = a.get("accessibilityText") or a.get("title") or a.get("text") or a.get("value") or ""
    n = AXNode(
        # NOTE: Maestro 层级无 UI 类型字段; role 暂存 resource-id 作代理, 待真实 role 源(XCTest)接入
        role=a.get("resource-id", "") or "",
        label=label,
        raw_label=label,
        value=a.get("value", ""),
        frame_pt=_parse_bounds(a.get("bounds", "")),
        enabled=a.get("enabled", "true") == "true",
    )
    n.children = [parse_maestro(c, depth + 1) for c in node.get("children", [])]
    return n

def flatten(root: AXNode) -> list[AXNode]:
    out: list[AXNode] = []
    def walk(n: AXNode):
        out.append(n)
        for c in n.children:
            walk(c)
    walk(root)
    return out

def dedup(nodes: list[AXNode]) -> list[AXNode]:
    seen: dict[tuple, AXNode] = {}
    for n in nodes:
        if not n.label.strip():
            continue
        fp = n.frame_pt
        key = (n.label, None if fp is None else (fp.x, fp.y, fp.w, fp.h))
        seen.setdefault(key, n)
    return list(seen.values())

def _has_pua_glyph(s: str) -> bool:
    return any(0xE000 <= ord(ch) <= 0xF8FF for ch in s)

def quality_stats(nodes: list[AXNode]) -> dict:
    labeled = [n for n in nodes if n.label.strip()]
    label_counts: dict[str, int] = {}
    for n in labeled:
        label_counts[n.label] = label_counts.get(n.label, 0) + 1
    return {
        "total": len(nodes),
        "with_text": len(labeled),
        # 取所有节点子树深度的最大值 = 根的子树深度 = 树高; 与列表顺序/过滤无关
        "max_depth": max((_max_depth(n) for n in nodes), default=0),
        "glyph_icons": sum(1 for n in labeled if _has_pua_glyph(n.label)),
        "dup_labels": sum(1 for v in label_counts.values() if v > 1),
    }

def _max_depth(n: AXNode) -> int:
    return 1 + max((_max_depth(c) for c in n.children), default=0)
