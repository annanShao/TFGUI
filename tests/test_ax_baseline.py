import pytest
import json

from tfgui.axtree import parse_maestro, flatten, quality_stats


@pytest.mark.device
def test_titanlog_hierarchy_parses():
    tree = parse_maestro(json.load(open("fixtures/titanlog_login_hierarchy.json")))
    nodes = flatten(tree)
    assert len(nodes) > 10
    stats = quality_stats(nodes)
    assert stats["total"] > 10
