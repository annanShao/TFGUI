from PIL import Image
from tfgui.imaging import dhash, hamming, changed_ratio

def test_dhash_identical_zero_distance():
    img = Image.new("RGB", (200, 400), "white")
    assert hamming(dhash(img), dhash(img)) == 0

def test_changed_ratio_detects_change():
    a = Image.new("RGB", (100, 100), "white")
    b = a.copy()
    for x in range(50):
        for y in range(50):
            b.putpixel((x, y), (0, 0, 0))
    assert changed_ratio(a, b) > 0.1
