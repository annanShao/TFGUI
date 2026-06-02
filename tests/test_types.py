from tfgui.types import Rect, Point

def test_rect_center():
    assert Rect(10, 20, 100, 40).center() == Point(60, 40)

def test_rect_contains():
    r = Rect(0, 0, 100, 100)
    assert r.contains(Point(50, 50))
    assert not r.contains(Point(150, 50))
