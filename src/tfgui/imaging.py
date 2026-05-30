from __future__ import annotations
from PIL import Image
import numpy as np

def dhash(img: Image.Image, size: int = 8) -> int:
    g = img.convert("L").resize((size + 1, size), Image.BILINEAR)
    a = np.asarray(g, dtype=np.int16)
    diff = a[:, 1:] > a[:, :-1]
    bits = 0
    for b in diff.flatten():
        bits = (bits << 1) | int(b)
    return bits

def hamming(a: int, b: int) -> int:
    return bin(a ^ b).count("1")

def changed_ratio(a: Image.Image, b: Image.Image, thresh: int = 20) -> float:
    aa = np.asarray(a.convert("L").resize((128, 128)), dtype=np.int16)
    bb = np.asarray(b.convert("L").resize((128, 128)), dtype=np.int16)
    return float((np.abs(aa - bb) > thresh).mean())
