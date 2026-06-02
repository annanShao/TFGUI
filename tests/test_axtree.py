import json
from tfgui.axtree import parse_maestro, flatten, dedup, quality_stats
from tfgui.types import AXNode, Rect

def _tree():
    return parse_maestro(json.load(open("fixtures/settings_hierarchy.json")))

def test_flatten_nonempty():
    nodes = flatten(_tree())
    assert len(nodes) > 30

def test_quality_stats_keys():
    stats = quality_stats(flatten(_tree()))
    assert {"total", "with_text", "max_depth", "glyph_icons", "dup_labels"} <= stats.keys()
    assert stats["total"] > 30 and isinstance(stats["glyph_icons"], int)

def test_dedup_removes_actual_duplicates():
    # 同 (label, frame) 的容器+label 双层应被合并为一 (真实削减, 非永真断言)
    r = Rect(5, 5, 20, 20)
    nodes = [AXNode(label="累计记录", frame_pt=r),
             AXNode(label="累计记录", frame_pt=r),
             AXNode(label="其他", frame_pt=Rect(1, 1, 2, 2))]
    assert len(dedup(nodes)) == 2

def test_glyph_icons_detects_pua():
    # SF Symbol 私有区字形 (U+E000-F8FF) 应被识别为图标乱码 (承重逻辑, 用合成数据测)
    nodes = [AXNode(label=" 设置", frame_pt=Rect(0, 0, 10, 10)),
             AXNode(label="正常文本", frame_pt=Rect(0, 0, 10, 10))]
    assert quality_stats(nodes)["glyph_icons"] == 1

def test_max_depth_order_independent():
    # max_depth 不应依赖列表顺序 (回归: 之前取 nodes[0] 顺序敏感)
    leaf = AXNode(label="leaf", frame_pt=Rect(0, 0, 1, 1))
    mid = AXNode(label="mid", children=[leaf])
    root = AXNode(label="root", children=[mid])
    flat = flatten(root)
    assert quality_stats(flat)["max_depth"] == 3
    assert quality_stats(list(reversed(flat)))["max_depth"] == 3
