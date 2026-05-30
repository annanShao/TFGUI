import json
from tfgui.axtree import parse_maestro, flatten, dedup, quality_stats

def _tree():
    return parse_maestro(json.load(open("fixtures/settings_hierarchy.json")))

def test_flatten_nonempty():
    nodes = flatten(_tree())
    assert len(nodes) > 30

def test_dedup_reduces_or_equal():
    nodes = flatten(_tree())
    assert len(dedup(nodes)) <= len([n for n in nodes if n.label.strip()])

def test_quality_stats_keys():
    stats = quality_stats(flatten(_tree()))
    assert {"total", "with_text", "max_depth", "glyph_icons", "dup_labels"} <= stats.keys()
    assert stats["total"] > 30 and isinstance(stats["glyph_icons"], int)
