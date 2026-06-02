from tfgui.coords import CoordSpace
from tfgui.types import Rect

def test_point_to_pixel():
    cs = CoordSpace(scale=3.0, size_px=(1206, 2622))
    assert cs.pt_to_px(Rect(41, 91, 236, 13)) == Rect(123, 273, 708, 39)

def test_pixel_to_norm():
    cs = CoordSpace(scale=3.0, size_px=(1000, 2000))
    assert cs.px_to_norm(Rect(500, 1000, 0, 0)) == Rect(500, 500, 0, 0)

def test_norm_to_pixel_roundtrip():
    cs = CoordSpace(scale=3.0, size_px=(1206, 2622))
    r = Rect(300, 800, 0, 0)
    back = cs.norm_to_px(cs.px_to_norm(r))
    assert abs(back.x - r.x) < 1 and abs(back.y - r.y) < 1
