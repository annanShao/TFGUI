"""四法定位对比 (M1 Phase 6) — TitanLog 登录页.

对比四种"把目标描述变成点"的方法在真实 RN 屏上的命中率:
  1. AX-center   : 在 AX 树里按描述关键词文本匹配 → 取 frame 中心
  2. activation  : RN 不暴露 accessibilityActivationPoint → 退化为 AX-center (本脚本据此说明)
  3. hit-test    : 给一个候选点(GT中心), 解析"该点落在哪个最深 AX 元素" (点→元素, 与 1 的 元素→点 反向)
  4. vision      : 本地 grounder 看截图 → 点

GT = iOS 自报的 AX frame (point ×3 = px), 客观来源.
命中 = 预测点落入 GT bbox.

Run: .venv/bin/python scripts/four_way_compare.py
"""

from __future__ import annotations

import io
import json
import sys

from PIL import Image, ImageDraw

sys.path.insert(0, "src")
from tfgui.axtree import flatten, parse_maestro  # noqa: E402
from tfgui.grounding.service import GrounderService  # noqa: E402
from tfgui.types import Point, Rect  # noqa: E402

HIER = "fixtures/titanlog_login_hierarchy.json"
SHOT = "fixtures/titanlog_home.png"
DEVICE_W, DEVICE_H = 1206, 2622
DOWNSCALE_LONG = 1024

# (描述给 grounder/AX, AX 文本匹配关键词, GT bbox px, 类型)
TARGETS = [
    {"desc": "TITAN 大标题文字", "kw": ["TITAN"], "gt": [246, 486, 771, 213], "type": "文本"},
    {"desc": "短信验证码登录 标题", "kw": ["短信验证码登录", "验证码登录"], "gt": [84, 918, 1038, 102], "type": "文本"},
    {"desc": "获取验证码 按钮", "kw": ["获取验证码"], "gt": [846, 1341, 243, 84], "type": "文本按钮"},
    {"desc": "立即登录或注册 按钮", "kw": ["立即登录", "注册"], "gt": [84, 1503, 1038, 174], "type": "文本按钮"},
    {"desc": "使用 Apple 登录 按钮", "kw": ["Apple", "苹果"], "gt": [519, 2154, 168, 168], "type": "图标按钮(有label)"},
    {"desc": "顶部的闪电图标 logo", "kw": ["闪电", "logo", "图标", "lightning"], "gt": [513, 258, 180, 180], "type": "纯图标"},
    {"desc": "区号旁边的下拉箭头图标", "kw": ["下拉", "箭头", "chevron"], "gt": [231, 1149, 54, 54], "type": "纯图标"},
]


def _ax_nodes_px():
    """flatten AX nodes with px frames (point ×3)."""
    tree = parse_maestro(json.load(open(HIER)))
    out = []
    for n in flatten(tree):
        if n.frame_pt is None:
            continue
        f = n.frame_pt
        out.append((n.label, Rect(f.x * 3, f.y * 3, f.w * 3, f.h * 3)))
    return out


def _ax_center(target, nodes):
    """文本匹配: AX label 含任一关键词 → frame 中心 px."""
    for label, r in nodes:
        if label.strip() and any(kw in label for kw in target["kw"]):
            c = r.center()
            return (round(c.x), round(c.y)), label
    return None, None


def _hit_test(point, nodes):
    """点→最深(最小面积)含该点的 AX 元素."""
    best = None
    best_area = 1e18
    for label, r in nodes:
        if r.contains(Point(*point)) and r.w * r.h < best_area and r.w * r.h > 0:
            best_area = r.w * r.h
            best = (label, r)
    return best


def _downscale():
    img = Image.open(SHOT)
    w, h = img.size
    f = DOWNSCALE_LONG / max(w, h)
    small = img.resize((round(w * f), round(h * f)), Image.BILINEAR)
    small.convert("RGB").save("/tmp/fw_down.png")
    return "/tmp/fw_down.png", w / small.size[0]


def _in(point, gt):
    return Rect(*gt).contains(Point(*point))


def main():
    nodes = _ax_nodes_px()
    print(f"AX 节点(带frame): {len(nodes)}\n")

    print("加载 grounder...")
    g = GrounderService("mlx-community/Qwen2.5-VL-7B-Instruct-4bit")
    down_path, back = _downscale()

    overlay = Image.open(SHOT).convert("RGB")
    draw = ImageDraw.Draw(overlay)
    rows = []
    for t in TARGETS:
        gt = t["gt"]
        draw.rectangle([gt[0], gt[1], gt[0] + gt[2], gt[1] + gt[3]], outline=(0, 255, 0), width=4)

        ax_pt, ax_label = _ax_center(t, nodes)
        ax_hit = _in(ax_pt, gt) if ax_pt else False

        ht = _hit_test([gt[0] + gt[2] // 2, gt[1] + gt[3] // 2], nodes)
        ht_label = ht[0][:14] if ht else None

        res = g.locate(down_path, t["desc"], (DOWNSCALE_LONG, DOWNSCALE_LONG))
        v_pt = (round(res["point"][0] * back), round(res["point"][1] * back)) if res["point"] else None
        v_hit = _in(v_pt, gt) if v_pt else False
        if v_pt:
            draw.ellipse([v_pt[0] - 12, v_pt[1] - 12, v_pt[0] + 12, v_pt[1] + 12], outline=(255, 0, 0), width=4)

        rows.append({
            "desc": t["desc"], "type": t["type"],
            "ax_hit": ax_hit, "ax_label": (ax_label[:10] if ax_label else "—(无文本匹配)"),
            "ht_label": ht_label, "v_hit": v_hit, "v_ms": res["latency_ms"],
        })

    overlay.save("/tmp/fw_overlay.png")

    print("\n===== 四法定位对比 (TitanLog 登录页, GT=AX frame) =====")
    print(f"{'目标':16s}{'类型':14s}{'AX中心':8s}{'AX匹配到':12s}{'hit-test解析':14s}{'视觉':6s}{'视觉ms':8s}")
    axn = vn = 0
    for r in rows:
        axc = "✓" if r["ax_hit"] else "✗"
        vc = "✓" if r["v_hit"] else "✗"
        axn += r["ax_hit"]; vn += r["v_hit"]
        print(f"{r['desc']:16s}{r['type']:14s}{axc:8s}{r['ax_label']:12s}{str(r['ht_label']):14s}{vc:6s}{r['v_ms']:<8.0f}")
    print(f"\nAX-center 命中: {axn}/{len(rows)}   视觉命中: {vn}/{len(rows)}")
    print("注: activation-point 在 RN 上=AX-center(RN 不设激活点); hit-test 即使图标无文本也能解析到元素 → 视觉给点+hit-test 确认 = 融合补盲")
    print("overlay: /tmp/fw_overlay.png")


if __name__ == "__main__":
    main()
