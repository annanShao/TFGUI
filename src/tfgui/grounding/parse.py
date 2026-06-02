from __future__ import annotations
import json, re
_NUMS = re.compile(r"-?\d+\.?\d*")

def parse_point(text: str, size_px: tuple[int, int], normalized: bool = False) -> tuple[int, int]:
    try:
        obj = json.loads(text)
        if isinstance(obj, dict) and "x" in obj and "y" in obj:
            return _denorm(float(obj["x"]), float(obj["y"]), size_px, normalized)
    except Exception:
        pass
    nums = [float(n) for n in _NUMS.findall(text)]
    if len(nums) < 2:
        raise ValueError(f"no coords in: {text!r}")
    return _denorm(nums[0], nums[1], size_px, normalized)

def _denorm(x, y, size_px, normalized):
    if normalized:
        w, h = size_px
        return (round(x / 1000 * w), round(y / 1000 * h))
    return (round(x), round(y))
