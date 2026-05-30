"""
bench_grounders.py — Phase 5.3 latency/accuracy benchmark for GrounderService.

Measures full-res vs downscaled grounding latency on fixtures/titanlog_home.png.
Draws predicted points onto overlay images for visual inspection.
"""
from __future__ import annotations
import os
import sys
import pathlib

# Ensure src/ is on the path when run directly
ROOT = pathlib.Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "src"))

import time
import tempfile
from PIL import Image, ImageDraw, ImageFont

FIXTURE = ROOT / "fixtures" / "titanlog_home.png"
MODEL_ID = "mlx-community/Qwen2.5-VL-7B-Instruct-4bit"
LONG_SIDE = 1024  # downscale target

TARGETS = [
    "手机号输入框 phone number input field",
    "获取验证码 get-code button",
    "立即登录注册 login button",
    "Apple 登录按钮 Apple sign-in button",
]


def make_downscaled_image(src: pathlib.Path, long_side: int) -> tuple[pathlib.Path, tuple[int, int]]:
    """Return (tmp_path, (w, h)) for the downscaled image."""
    img = Image.open(src)
    w, h = img.size
    scale = long_side / max(w, h)
    new_w, new_h = round(w * scale), round(h * scale)
    img_small = img.resize((new_w, new_h), Image.LANCZOS)
    tmp = pathlib.Path(tempfile.mktemp(suffix=".png"))
    img_small.save(tmp)
    return tmp, (new_w, new_h)


def scale_point_up(pt: tuple[int, int] | None, small_size: tuple[int, int], full_size: tuple[int, int]):
    if pt is None:
        return None
    sx, sy = small_size
    fx, fy = full_size
    return (round(pt[0] * fx / sx), round(pt[1] * fy / sy))


def draw_overlay(base_path: pathlib.Path, points: list[tuple[int, int] | None], labels: list[str], out_path: str):
    img = Image.open(base_path).convert("RGB")
    draw = ImageDraw.Draw(img)
    colors = ["red", "blue", "green", "orange"]
    r = max(18, img.width // 60)
    for i, (pt, label) in enumerate(zip(points, labels)):
        color = colors[i % len(colors)]
        if pt is not None:
            x, y = pt
            draw.ellipse([x - r, y - r, x + r, y + r], outline=color, width=4)
            draw.line([x - r * 2, y, x + r * 2, y], fill=color, width=2)
            draw.line([x, y - r * 2, x, y + r * 2], fill=color, width=2)
        # Label in top-left corner stacked
        draw.text((10, 10 + i * 40), f"{color}: {label[:30]}", fill=color)
    img.save(out_path)
    print(f"  -> Overlay saved: {out_path}")


def main():
    from tfgui.grounding.service import GrounderService

    full_img = Image.open(FIXTURE)
    full_size = full_img.size  # (1206, 2622)
    print(f"Full image size: {full_size}")

    print(f"\nLoading model: {MODEL_ID} ...")
    t0 = time.perf_counter()
    svc = GrounderService(MODEL_ID)
    load_ms = round((time.perf_counter() - t0) * 1000)
    print(f"Model loaded in {load_ms} ms\n")

    down_path, down_size = make_downscaled_image(FIXTURE, LONG_SIDE)
    print(f"Downscaled size: {down_size}  (saved to {down_path})")

    full_results = []
    down_results = []

    print("\n" + "=" * 80)
    print(f"{'Target':<45} | {'Full pt':>14} | {'Full ms':>8} | {'Down pt (scaled)':>18} | {'Down ms':>8}")
    print("=" * 80)

    for desc in TARGETS:
        # --- Full resolution ---
        r_full = svc.locate(str(FIXTURE), desc, full_size)
        full_results.append(r_full)

        # --- Downscaled ---
        r_down_raw = svc.locate(str(down_path), desc, down_size)
        # Scale coordinates back up to full-res space
        pt_up = scale_point_up(r_down_raw["point"], down_size, full_size)
        r_down = dict(r_down_raw, point_scaled=pt_up)
        down_results.append(r_down)

        pt_full_str = str(r_full["point"]) if r_full["point"] else "FAIL"
        pt_down_str = str(pt_up) if pt_up else "FAIL"
        print(f"{desc[:44]:<45} | {pt_full_str:>14} | {r_full['latency_ms']:>7.0f}ms | {pt_down_str:>18} | {r_down_raw['latency_ms']:>7.0f}ms")

    print("=" * 80)

    # Summary stats
    full_latencies = [r["latency_ms"] for r in full_results]
    down_latencies = [r["latency_ms"] for r in down_results]
    avg_full = sum(full_latencies) / len(full_latencies)
    avg_down = sum(down_latencies) / len(down_latencies)
    speedup = avg_full / avg_down if avg_down > 0 else float("inf")

    print(f"\nAverage latency — full-res: {avg_full:.0f} ms | downscaled: {avg_down:.0f} ms | speedup: {speedup:.2f}x")

    # Token counts (if available via GenerationResult attributes)
    # We call locate() which returns a dict without the raw GenerationResult.
    # Re-run one call to inspect the raw output object for token info.
    print("\n[Checking token counts on one call...]")
    try:
        from mlx_vlm import generate, apply_chat_template
        from mlx_vlm.utils import load_config
        from tfgui.grounding.service import GROUND_PROMPT
        config = svc.config
        prompt = apply_chat_template(svc.processor, config, GROUND_PROMPT.format(desc=TARGETS[0]), num_images=1)
        raw_out = generate(svc.model, svc.processor, prompt, image=[str(FIXTURE)], max_tokens=64, verbose=False)
        attrs = {k: getattr(raw_out, k, None) for k in ["prompt_tokens", "generation_tokens", "input_tokens", "tokens"]}
        print(f"  Full-res GenerationResult attrs: {attrs}")
        raw_out_down = generate(svc.model, svc.processor, prompt, image=[str(down_path)], max_tokens=64, verbose=False)
        attrs_down = {k: getattr(raw_out_down, k, None) for k in ["prompt_tokens", "generation_tokens", "input_tokens", "tokens"]}
        print(f"  Downscaled GenerationResult attrs: {attrs_down}")
    except Exception as e:
        print(f"  Token count inspection failed: {e}")

    # Draw overlays
    full_points = [r["point"] for r in full_results]
    down_points_scaled = [r.get("point_scaled") for r in down_results]

    draw_overlay(FIXTURE, full_points, TARGETS, "/tmp/grounder_overlay_full.png")
    draw_overlay(FIXTURE, down_points_scaled, TARGETS, "/tmp/grounder_overlay_down.png")

    # Raw output inspection
    print("\n[Raw model outputs]")
    for desc, r_full, r_down in zip(TARGETS, full_results, down_results):
        print(f"  {desc[:40]}")
        print(f"    full  raw: {r_full['raw']!r}")
        print(f"    down  raw: {r_down['raw']!r}")

    # Clean up temp file
    try:
        os.unlink(down_path)
    except Exception:
        pass

    print("\nDone.")


if __name__ == "__main__":
    main()
