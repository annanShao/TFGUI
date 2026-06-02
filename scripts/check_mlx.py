"""验证 mlx-vlm 能加载一个小 VLM 并对一张图做一次推理。

mlx-vlm 版本: 0.5.0
实际 API:
  - from mlx_vlm import load, generate, apply_chat_template
  - from mlx_vlm.utils import load_config
  - generate() 返回 GenerationResult，输出文本用 .text 取
"""
import sys
import time

from mlx_vlm import apply_chat_template, generate, load
from mlx_vlm.utils import load_config

MODEL = "mlx-community/Qwen2.5-VL-7B-Instruct-4bit"  # M3 Max 基线，保证 MLX 可用
img = sys.argv[1] if len(sys.argv) > 1 else "fixtures/titanlog_home.png"

t0 = time.time()
model, processor = load(MODEL)
load_time = time.time() - t0
print(f"load: {load_time:.1f}s")

config = load_config(MODEL)
prompt = apply_chat_template(
    processor, config, "用一句话描述这张手机截图。", num_images=1
)

t1 = time.time()
result = generate(model, processor, prompt, image=img, max_tokens=64, verbose=False)
infer_time = time.time() - t1

output_text = result.text if hasattr(result, "text") else str(result)
print(f"infer: {infer_time:.2f}s")
print(f"输出: {output_text}")
print(
    f"\n--- 汇总 ---\n模型: {MODEL}\nmlx-vlm: 0.5.0\n加载: {load_time:.1f}s  推理: {infer_time:.2f}s"
)
