from tfgui.grounding.parse import parse_point

def test_parse_xml_point():
    assert parse_point("<point>520, 880</point>", (1206, 2622)) == (520, 880)

def test_parse_normalized_0_1000():
    px = parse_point("(500, 500)", (1000, 2000), normalized=True)
    assert px == (500, 1000)

def test_parse_json_xy():
    assert parse_point('{"x": 100, "y": 200}', (1206, 2622)) == (100, 200)
