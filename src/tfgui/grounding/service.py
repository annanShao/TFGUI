from __future__ import annotations
import time
from mlx_vlm import load, generate, apply_chat_template
from mlx_vlm.utils import load_config
from tfgui.grounding.parse import parse_point

GROUND_PROMPT = ("In this phone screenshot, find the UI element best matching: \"{desc}\". "
                 "Output ONLY the pixel coordinate of its center as (x, y). No other text.")

class GrounderService:
    def __init__(self, model_id: str, normalized_output: bool = False):
        self.model_id = model_id
        self.normalized = normalized_output
        self.model, self.processor = load(model_id)
        self.config = load_config(model_id)

    def locate(self, image_path: str, desc: str, size_px, max_tokens: int = 64) -> dict:
        prompt = apply_chat_template(self.processor, self.config,
                                     GROUND_PROMPT.format(desc=desc), num_images=1)
        t = time.perf_counter()
        out = generate(self.model, self.processor, prompt, image=[image_path],
                       max_tokens=max_tokens, verbose=False)
        latency_ms = round((time.perf_counter() - t) * 1000, 1)
        text = getattr(out, "text", out)
        try:
            x, y = parse_point(text, size_px, normalized=self.normalized)
        except ValueError:
            return {"point": None, "raw": text, "latency_ms": latency_ms}
        return {"point": (x, y), "raw": text, "latency_ms": latency_ms}
