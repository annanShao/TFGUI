# M1: 单步延迟基准 + 风险通道验证 + Grounder 选型 — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在本机 iOS 26.1 模拟器 + RN app "TitanLog" 上，用真实数据证明融合双通道架构的单步延迟 ≪ Maestro，验证 4 条高风险通道是否成立，并定下本地 grounder 主力。

**Architecture:** 用 idb（Meta 的 iOS Development Bridge，已实现 Indigo HID / describe-all AX / describe-point hit-test / 视频流）作为 M1 的通道验证载体，最小化逆向工作。`tfgui` 包提供干净的 `SimulatorBackend` 抽象 + 测量 harness；纯逻辑（坐标统一 / AX 扁平去重 / pHash / 报告）走 TDD，通道探针走"对活着的模拟器实测 + 断言"。产物是一份带真实数字的基准报告。

**Tech Stack:** Python 3.12 (venv) · pytest · idb (fb-idb + idb-companion) · mlx-vlm (Apple Silicon VLM 推理) · Pillow/numpy · xcrun simctl/maestro（基线对照）。

**约定：**
- 目标设备 UDID：`D0B71B33-9506-4D9A-BCC5-DDAD6EDAEADA`（iPhone 17 Pro, iOS 26.1, booted）。代码里读环境变量 `TFGUI_UDID`，默认回退该值。
- 执行前先开分支：`git switch -c m1-latency-benchmark`（当前在 main，勿直接在 main 上做实现）。
- 每条通道探针都标了**回退**；探针失败不阻塞计划——记录"该路径在 iOS 26 不可用 + 走回退"本身就是 M1 的有效产出。

---

## File Structure

```
pyproject.toml                      # 包配置 + 依赖 + pytest 配置
src/tfgui/__init__.py
src/tfgui/types.py                  # Rect/Point/Frame/AXNode/Element 数据结构
src/tfgui/coords.py                 # CoordSpace: point↔pixel↔norm(0-1000) 统一
src/tfgui/axtree.py                 # AX 树扁平化 + 去重 + 质量统计
src/tfgui/imaging.py                # dHash 感知哈希 + 区域 diff
src/tfgui/timing.py                 # 延迟计时 util (多次采样 + 统计)
src/tfgui/device/base.py            # DeviceBackend 抽象接口
src/tfgui/device/simulator.py       # SimulatorBackend: 封装 idb/simctl 各通道
src/tfgui/grounding/service.py      # GrounderService: mlx-vlm 加载 + locate
src/tfgui/grounding/parse.py        # 解析 VLM 输出坐标 (含 0-1000 归一化处理)
src/tfgui/bench/runners.py          # 各通道测量 runner
src/tfgui/bench/locate_compare.py   # 四法定位命中率对比
src/tfgui/bench/report.py           # 汇总报告生成
tests/...                           # 对应单测
fixtures/titanlog_hierarchy.json    # 真实 AX dump (已有 /tmp/hier1.json 来源)
fixtures/titanlog_home.png          # 真实截图
docs/research/m1-benchmark.md       # 最终基准报告 (产物)
```

---

## Phase 0 — 脚手架与工具链

### Task 0.1: Python 项目脚手架 + pytest 跑通

**Files:**
- Create: `pyproject.toml`
- Create: `src/tfgui/__init__.py`
- Create: `tests/test_smoke.py`

- [ ] **Step 1: 写脚手架文件**

`pyproject.toml`:
```toml
[project]
name = "tfgui"
version = "0.1.0"
description = "Fast/precise iOS GUI agent harness"
requires-python = ">=3.12"
dependencies = ["pillow>=10.0", "numpy>=1.26"]

[project.optional-dependencies]
grounding = ["mlx-vlm>=0.1.0"]
dev = ["pytest>=8.0", "ruff>=0.5"]

[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[tool.setuptools.packages.find]
where = ["src"]

[tool.pytest.ini_options]
pythonpath = ["src"]
markers = ["device: 需连接活着的模拟器", "slow: 加载模型等慢测试"]
```

`src/tfgui/__init__.py`:
```python
__version__ = "0.1.0"
```

`tests/test_smoke.py`:
```python
import tfgui

def test_version():
    assert tfgui.__version__ == "0.1.0"
```

- [ ] **Step 2: 建 venv + 装依赖**

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```
Expected: 安装成功，无报错。

- [ ] **Step 3: 跑 smoke 测试**

Run: `.venv/bin/pytest tests/test_smoke.py -v`
Expected: `1 passed`

- [ ] **Step 4: Commit**

```bash
git add pyproject.toml src/tfgui/__init__.py tests/test_smoke.py
git commit -m "chore: python 项目脚手架 + pytest"
```

---

### Task 0.2: 安装并验证 idb 能驱动 iOS 26.1 模拟器（关键风险点）

**Files:**
- Create: `scripts/check_idb.sh`

- [ ] **Step 1: 安装 idb**

```bash
brew tap facebook/fb
brew install idb-companion
.venv/bin/pip install fb-idb
```

- [ ] **Step 2: 写探活脚本**

`scripts/check_idb.sh`:
```bash
#!/usr/bin/env bash
set -euo pipefail
UDID="${TFGUI_UDID:-D0B71B33-9506-4D9A-BCC5-DDAD6EDAEADA}"
echo "== list-targets =="; idb list-targets
echo "== describe-all (前5行) =="; idb ui describe-all --udid "$UDID" 2>&1 | head -5
echo "== describe-point 100,300 =="; idb ui describe-point 100 300 --udid "$UDID" 2>&1 | head -5
echo "== tap 烟测 (点屏幕中上部, 安全区域) =="; idb ui tap 100 100 --udid "$UDID" && echo "tap OK"
```

- [ ] **Step 3: 运行探活，记录结果**

Run: `chmod +x scripts/check_idb.sh && ./scripts/check_idb.sh`
Expected（成立）：describe-all 输出 JSON 元素数组、describe-point 输出单元素、tap 返回 OK。
**若失败**（iOS 26 不兼容）：记录具体错误到 `docs/research/m1-benchmark.md` 的"风险通道"节，本计划改用回退——AX 走 Task 3.3 的 Maestro/自建 XCTest，注入走 `xcrun simctl` + XCTest。继续后续任务（idb 失败不阻塞 grounder/逻辑任务）。

- [ ] **Step 4: Commit**

```bash
git add scripts/check_idb.sh
git commit -m "chore: idb 安装 + iOS26 通道探活脚本"
```

---

### Task 0.3: 验证 mlx-vlm 可加载并推理一个 VLM

**Files:**
- Create: `scripts/check_mlx.py`

- [ ] **Step 1: 装 mlx-vlm**

```bash
.venv/bin/pip install -e ".[grounding]"
```

- [ ] **Step 2: 写最小推理脚本**

`scripts/check_mlx.py`:
```python
"""验证 mlx-vlm 能加载一个小 VLM 并对一张图做一次推理。"""
import sys, time
from mlx_vlm import load, generate
from mlx_vlm.prompt_utils import apply_chat_template
from mlx_vlm.utils import load_config

MODEL = "mlx-community/Qwen2.5-VL-7B-Instruct-4bit"  # M1 基线，保证 MLX 可用
img = sys.argv[1] if len(sys.argv) > 1 else "fixtures/titanlog_home.png"

t = time.time()
model, processor = load(MODEL)
print(f"load: {time.time()-t:.1f}s")
config = load_config(MODEL)
prompt = apply_chat_template(processor, config, "用一句话描述这张手机截图。", num_images=1)
t = time.time()
out = generate(model, processor, prompt, [img], max_tokens=64, verbose=False)
print(f"infer: {time.time()-t:.2f}s\n输出: {out}")
```

- [ ] **Step 3: 抓一张真实截图当 fixture + 跑推理**

```bash
mkdir -p fixtures
xcrun simctl io "${TFGUI_UDID:-D0B71B33-9506-4D9A-BCC5-DDAD6EDAEADA}" screenshot fixtures/titanlog_home.png
.venv/bin/python scripts/check_mlx.py fixtures/titanlog_home.png
```
Expected: 打印 load/infer 耗时 + 一句中文描述。首次会下载模型（数 GB）。

- [ ] **Step 4: Commit**

```bash
git add scripts/check_mlx.py
git commit -m "chore: mlx-vlm 探活 + 基线 Qwen2.5-VL"
```

---

## Phase 1 — 纯逻辑核心（TDD）

### Task 1.1: 数据结构

**Files:**
- Create: `src/tfgui/types.py`
- Test: `tests/test_types.py`

- [ ] **Step 1: 写失败测试**

`tests/test_types.py`:
```python
from tfgui.types import Rect, Point

def test_rect_center():
    assert Rect(10, 20, 100, 40).center() == Point(60, 40)

def test_rect_contains():
    r = Rect(0, 0, 100, 100)
    assert r.contains(Point(50, 50))
    assert not r.contains(Point(150, 50))
```

- [ ] **Step 2: 跑测试确认失败**

Run: `.venv/bin/pytest tests/test_types.py -v`
Expected: FAIL（`ModuleNotFoundError: tfgui.types`）

- [ ] **Step 3: 实现**

`src/tfgui/types.py`:
```python
from __future__ import annotations
from dataclasses import dataclass, field

@dataclass(frozen=True)
class Point:
    x: float
    y: float

@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    w: float
    h: float
    def center(self) -> Point:
        return Point(self.x + self.w / 2, self.y + self.h / 2)
    def contains(self, p: Point) -> bool:
        return self.x <= p.x <= self.x + self.w and self.y <= p.y <= self.y + self.h

@dataclass
class AXNode:
    role: str = ""
    label: str = ""
    raw_label: str = ""
    value: str = ""
    frame_pt: Rect | None = None
    frame_px: Rect | None = None
    frame_norm: Rect | None = None
    enabled: bool = True
    activation_point_px: Point | None = None
    children: list["AXNode"] = field(default_factory=list)

@dataclass
class Element:
    id: str
    source: str            # "ax" | "vision" | "fused"
    role: str
    name: str
    bbox_px: Rect
    bbox_norm: Rect | None = None
    tap_point_px: Point | None = None
    confidence: float = 1.0
    ax_ref: AXNode | None = None
```

- [ ] **Step 4: 跑测试确认通过**

Run: `.venv/bin/pytest tests/test_types.py -v`
Expected: `2 passed`

- [ ] **Step 5: Commit**

```bash
git add src/tfgui/types.py tests/test_types.py
git commit -m "feat: 核心数据结构 Rect/Point/AXNode/Element"
```

---

### Task 1.2: 坐标统一 CoordSpace（头号静默失败点）

**Files:**
- Create: `src/tfgui/coords.py`
- Test: `tests/test_coords.py`

- [ ] **Step 1: 写失败测试**

`tests/test_coords.py`:
```python
from tfgui.coords import CoordSpace
from tfgui.types import Rect

def test_point_to_pixel():
    cs = CoordSpace(scale=3.0, size_px=(1206, 2622))
    assert cs.pt_to_px(Rect(41, 91, 236, 13)) == Rect(123, 273, 708, 39)

def test_pixel_to_norm():
    cs = CoordSpace(scale=3.0, size_px=(1000, 2000))
    # 像素 (500,1000) -> 归一化 0-1000 -> (500, 500)
    assert cs.px_to_norm(Rect(500, 1000, 0, 0)) == Rect(500, 500, 0, 0)

def test_norm_to_pixel_roundtrip():
    cs = CoordSpace(scale=3.0, size_px=(1206, 2622))
    r = Rect(300, 800, 0, 0)
    back = cs.norm_to_px(cs.px_to_norm(r))
    assert abs(back.x - r.x) < 1 and abs(back.y - r.y) < 1
```

- [ ] **Step 2: 跑测试确认失败**

Run: `.venv/bin/pytest tests/test_coords.py -v`
Expected: FAIL（`ModuleNotFoundError`）

- [ ] **Step 3: 实现**

`src/tfgui/coords.py`:
```python
from __future__ import annotations
from dataclasses import dataclass
from tfgui.types import Rect

@dataclass
class CoordSpace:
    """统一三套坐标: point(AX) / pixel(截图) / norm(0-1000, 给 VLM)。"""
    scale: float            # point -> pixel, 本机 = 3.0
    size_px: tuple[int, int]  # (w, h) 像素

    def pt_to_px(self, r: Rect) -> Rect:
        s = self.scale
        return Rect(r.x * s, r.y * s, r.w * s, r.h * s)

    def px_to_norm(self, r: Rect) -> Rect:
        w, h = self.size_px
        return Rect(round(r.x / w * 1000), round(r.y / h * 1000),
                    round(r.w / w * 1000), round(r.h / h * 1000))

    def norm_to_px(self, r: Rect) -> Rect:
        w, h = self.size_px
        return Rect(r.x / 1000 * w, r.y / 1000 * h,
                    r.w / 1000 * w, r.h / 1000 * h)
```

- [ ] **Step 4: 跑测试确认通过**

Run: `.venv/bin/pytest tests/test_coords.py -v`
Expected: `3 passed`

- [ ] **Step 5: Commit**

```bash
git add src/tfgui/coords.py tests/test_coords.py
git commit -m "feat: CoordSpace 坐标统一 (point/pixel/norm)"
```

---

### Task 1.3: AX 树扁平化 + 去重 + 质量统计

**Files:**
- Create: `src/tfgui/axtree.py`
- Create: `fixtures/titanlog_hierarchy.json`（来自真实 dump）
- Test: `tests/test_axtree.py`

- [ ] **Step 1: 落地真实 fixture**

```bash
mkdir -p fixtures
# 用 maestro 取一份真实层级 (Phase 3 还会复用)
maestro --device "${TFGUI_UDID:-D0B71B33-9506-4D9A-BCC5-DDAD6EDAEADA}" hierarchy > /tmp/hraw.json 2>/dev/null
# maestro 输出带 "None: " 前缀，截取首个 '{' 之后
python3 -c "d=open('/tmp/hraw.json').read(); open('fixtures/titanlog_hierarchy.json','w').write(d[d.find('{'):])"
```

- [ ] **Step 2: 写失败测试**

`tests/test_axtree.py`:
```python
import json
from tfgui.axtree import parse_maestro, flatten, dedup, quality_stats

def _tree():
    return parse_maestro(json.load(open("fixtures/titanlog_hierarchy.json")))

def test_flatten_nonempty():
    nodes = flatten(_tree())
    assert len(nodes) > 50

def test_dedup_removes_duplicate_labels():
    nodes = flatten(_tree())
    deduped = dedup(nodes)
    assert len(deduped) < len(nodes)  # 29 种重复标签应被合并

def test_quality_stats_keys():
    stats = quality_stats(flatten(_tree()))
    assert {"total", "with_text", "max_depth", "glyph_icons", "dup_labels"} <= stats.keys()
    assert stats["glyph_icons"] >= 1  # SF Symbol 私有区字形
```

- [ ] **Step 3: 跑测试确认失败**

Run: `.venv/bin/pytest tests/test_axtree.py -v`
Expected: FAIL（`ModuleNotFoundError`）

- [ ] **Step 4: 实现**

`src/tfgui/axtree.py`:
```python
from __future__ import annotations
import re
from tfgui.types import AXNode, Rect

_BOUNDS = re.compile(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]")

def _parse_bounds(s: str) -> Rect | None:
    m = _BOUNDS.match(s or "")
    if not m:
        return None
    x1, y1, x2, y2 = map(int, m.groups())
    return Rect(x1, y1, x2 - x1, y2 - y1)

def parse_maestro(node: dict, depth: int = 0) -> AXNode:
    a = node.get("attributes", {})
    label = a.get("accessibilityText") or a.get("title") or a.get("text") or a.get("value") or ""
    n = AXNode(
        role=a.get("resource-id", "") or "",
        label=label,
        raw_label=label,
        value=a.get("value", ""),
        frame_pt=_parse_bounds(a.get("bounds", "")),
        enabled=a.get("enabled") == "true",
    )
    n.children = [parse_maestro(c, depth + 1) for c in node.get("children", [])]
    return n

def flatten(root: AXNode) -> list[AXNode]:
    out: list[AXNode] = []
    def walk(n: AXNode):
        out.append(n)
        for c in n.children:
            walk(c)
    walk(root)
    return out

def dedup(nodes: list[AXNode]) -> list[AXNode]:
    """合并 (label, bounds) 相同的容器+label 双层节点。"""
    seen: dict[tuple, AXNode] = {}
    for n in nodes:
        if not n.label.strip():
            continue
        key = (n.label, None if n.frame_pt is None else (n.frame_pt.x, n.frame_pt.y, n.frame_pt.w, n.frame_pt.h))
        seen.setdefault(key, n)
    return list(seen.values())

def _has_pua_glyph(s: str) -> bool:
    return any(0xE000 <= ord(ch) <= 0xF8FF for ch in s)

def quality_stats(nodes: list[AXNode]) -> dict:
    labeled = [n for n in nodes if n.label.strip()]
    label_counts: dict[str, int] = {}
    for n in labeled:
        label_counts[n.label] = label_counts.get(n.label, 0) + 1
    return {
        "total": len(nodes),
        "with_text": len(labeled),
        "max_depth": _max_depth_from_flat(nodes),
        "glyph_icons": sum(1 for n in labeled if _has_pua_glyph(n.label)),
        "dup_labels": sum(1 for v in label_counts.values() if v > 1),
    }

def _max_depth_from_flat(nodes: list[AXNode]) -> int:
    # 从根重新算深度（flat 列表已含全部节点，按 children 递归）
    if not nodes:
        return 0
    def depth(n: AXNode) -> int:
        return 1 + (max((depth(c) for c in n.children), default=0))
    return depth(nodes[0])
```

- [ ] **Step 5: 跑测试确认通过**

Run: `.venv/bin/pytest tests/test_axtree.py -v`
Expected: `3 passed`

- [ ] **Step 6: Commit**

```bash
git add src/tfgui/axtree.py tests/test_axtree.py fixtures/titanlog_hierarchy.json
git commit -m "feat: AX 树解析/扁平/去重/质量统计 + 真实 fixture"
```

---

### Task 1.4: 计时 util + 感知哈希/区域 diff

**Files:**
- Create: `src/tfgui/timing.py`
- Create: `src/tfgui/imaging.py`
- Test: `tests/test_timing.py`, `tests/test_imaging.py`

- [ ] **Step 1: 写失败测试**

`tests/test_timing.py`:
```python
import time
from tfgui.timing import measure

def test_measure_collects_samples():
    r = measure(lambda: time.sleep(0.01), n=5)
    assert r["n"] == 5
    assert r["mean_ms"] >= 10
    assert "p50_ms" in r and "min_ms" in r and "max_ms" in r
```

`tests/test_imaging.py`:
```python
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
```

- [ ] **Step 2: 跑确认失败**

Run: `.venv/bin/pytest tests/test_timing.py tests/test_imaging.py -v`
Expected: FAIL（`ModuleNotFoundError`）

- [ ] **Step 3: 实现**

`src/tfgui/timing.py`:
```python
from __future__ import annotations
import time
from statistics import mean, median
from typing import Callable

def measure(fn: Callable[[], object], n: int = 5, warmup: int = 1) -> dict:
    for _ in range(warmup):
        fn()
    samples = []
    for _ in range(n):
        t = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - t) * 1000)
    return {
        "n": n,
        "mean_ms": round(mean(samples), 1),
        "p50_ms": round(median(samples), 1),
        "min_ms": round(min(samples), 1),
        "max_ms": round(max(samples), 1),
        "samples_ms": [round(s, 1) for s in samples],
    }
```

`src/tfgui/imaging.py`:
```python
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
```

- [ ] **Step 4: 跑确认通过**

Run: `.venv/bin/pytest tests/test_timing.py tests/test_imaging.py -v`
Expected: `3 passed`

- [ ] **Step 5: Commit**

```bash
git add src/tfgui/timing.py src/tfgui/imaging.py tests/test_timing.py tests/test_imaging.py
git commit -m "feat: 计时 util + dHash/区域 diff"
```

---

## Phase 2 — 设备后端 + 捕获通道测量

### Task 2.1: DeviceBackend 接口 + SimulatorBackend 捕获/AX/注入/hit-test 封装

**Files:**
- Create: `src/tfgui/device/base.py`
- Create: `src/tfgui/device/simulator.py`
- Test: `tests/test_simulator.py`（标 `@pytest.mark.device`）

- [ ] **Step 1: 写失败测试（device 标记，需活模拟器）**

`tests/test_simulator.py`:
```python
import pytest
from tfgui.device.simulator import SimulatorBackend

@pytest.mark.device
def test_capture_returns_frame():
    be = SimulatorBackend()
    f = be.capture()
    assert f.size_px[0] > 0 and f.size_px[1] > 0
    assert len(f.pixels_png) > 1000

@pytest.mark.device
def test_read_ax_via_idb_or_skip():
    be = SimulatorBackend()
    try:
        nodes = be.read_ax_idb()
    except RuntimeError as e:
        pytest.skip(f"idb AX 不可用 (iOS26 风险已记录): {e}")
    assert isinstance(nodes, list)
```

- [ ] **Step 2: 跑确认失败**

Run: `.venv/bin/pytest tests/test_simulator.py -v -m device`
Expected: FAIL（`ModuleNotFoundError`）

- [ ] **Step 3: 实现接口 + 封装**

`src/tfgui/device/base.py`:
```python
from __future__ import annotations
from typing import Protocol
from tfgui.types import Frame, Point, AXNode

class DeviceBackend(Protocol):
    def capture(self) -> Frame: ...
    def read_ax_idb(self) -> list[AXNode]: ...
    def hit_test(self, p: Point) -> dict | None: ...
    def tap(self, p: Point) -> None: ...
```

在 `src/tfgui/types.py` 末尾追加 `Frame`：
```python
@dataclass
class Frame:
    pixels_png: bytes
    size_px: tuple[int, int]
    scale: float = 3.0
```
（追加后无需改已有测试。）

`src/tfgui/device/simulator.py`:
```python
from __future__ import annotations
import io, json, os, subprocess
from PIL import Image
from tfgui.types import Frame, Point, AXNode, Rect

DEFAULT_UDID = "D0B71B33-9506-4D9A-BCC5-DDAD6EDAEADA"

class SimulatorBackend:
    def __init__(self, udid: str | None = None):
        self.udid = udid or os.environ.get("TFGUI_UDID", DEFAULT_UDID)

    # ---- 捕获: simctl 截图 (M1 基线路径) ----
    def capture(self) -> Frame:
        png = subprocess.run(
            ["xcrun", "simctl", "io", self.udid, "screenshot", "-"],
            capture_output=True, check=True).stdout
        img = Image.open(io.BytesIO(png))
        return Frame(pixels_png=png, size_px=img.size, scale=3.0)

    # ---- AX: idb describe-all ----
    def read_ax_idb(self) -> list[AXNode]:
        r = subprocess.run(["idb", "ui", "describe-all", "--udid", self.udid],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.strip()[:200] or "idb describe-all 失败")
        data = json.loads(r.stdout)
        out = []
        for e in data:
            fr = e.get("frame", {})
            out.append(AXNode(
                role=e.get("type", ""),
                label=e.get("AXLabel") or e.get("title") or "",
                value=str(e.get("AXValue") or ""),
                frame_px=Rect(fr.get("x", 0), fr.get("y", 0), fr.get("width", 0), fr.get("height", 0)),
                enabled=bool(e.get("enabled", True)),
            ))
        return out

    # ---- hit-test: idb describe-point ----
    def hit_test(self, p: Point) -> dict | None:
        r = subprocess.run(["idb", "ui", "describe-point", str(int(p.x)), str(int(p.y)),
                            "--udid", self.udid], capture_output=True, text=True)
        if r.returncode != 0 or not r.stdout.strip():
            return None
        return json.loads(r.stdout)

    # ---- 注入: idb tap ----
    def tap(self, p: Point) -> None:
        subprocess.run(["idb", "ui", "tap", str(int(p.x)), str(int(p.y)),
                       "--udid", self.udid], check=True)
```

> 注：idb describe-all 的坐标单位需在 Task 3.2 实测确认（point 还是 pixel）；若为 point，读取处乘 scale 或交给 CoordSpace 统一。

- [ ] **Step 4: 跑确认通过（或 idb 不可用时 skip）**

Run: `.venv/bin/pytest tests/test_simulator.py -v -m device`
Expected: `test_capture` PASS；`test_read_ax` PASS 或 SKIP（idb 不可用，已记录风险）。

- [ ] **Step 5: Commit**

```bash
git add src/tfgui/device/ tests/test_simulator.py src/tfgui/types.py
git commit -m "feat: SimulatorBackend 封装 (capture/ax/hit-test/tap)"
```

---

### Task 2.2: 捕获延迟测量 runner

**Files:**
- Create: `src/tfgui/bench/runners.py`
- Create: `src/tfgui/bench/__init__.py`

- [ ] **Step 1: 实现捕获测量**

`src/tfgui/bench/__init__.py`: （空文件）

`src/tfgui/bench/runners.py`:
```python
from __future__ import annotations
import subprocess
from tfgui.device.simulator import SimulatorBackend
from tfgui.timing import measure

def bench_capture(be: SimulatorBackend) -> dict:
    """simctl 截图端到端延迟。"""
    return measure(be.capture, n=10)

def bench_capture_jpeg_stdout(be: SimulatorBackend) -> dict:
    """对照: JPEG -> stdout (更快路径候选)。"""
    def shot():
        subprocess.run(["xcrun", "simctl", "io", be.udid, "screenshot",
                        "--type=jpeg", "-"], capture_output=True, check=True)
    return measure(shot, n=10)
```

- [ ] **Step 2: 跑测量（device），打印结果**

Run:
```bash
.venv/bin/python -c "from tfgui.device.simulator import SimulatorBackend as S; from tfgui.bench.runners import bench_capture, bench_capture_jpeg_stdout; be=S(); print('PNG', bench_capture(be)); print('JPEG', bench_capture_jpeg_stdout(be))"
```
Expected: 打印两组 mean/p50/min/max（预期 PNG ~170ms，JPEG 可能更低）。记下数字供报告。

- [ ] **Step 3: Commit**

```bash
git add src/tfgui/bench/
git commit -m "feat: 捕获延迟测量 runner"
```

---

## Phase 3 — AX 通道测量 + 质量

### Task 3.1: Maestro 基线测量

**Files:**
- Modify: `src/tfgui/bench/runners.py`

- [ ] **Step 1: 加 Maestro 基线 runner**

在 `runners.py` 追加：
```python
import json as _json

def bench_maestro_hierarchy(udid: str) -> dict:
    def dump():
        subprocess.run(["maestro", "--device", udid, "hierarchy"],
                       capture_output=True, check=False)
    return measure(dump, n=5, warmup=1)

def maestro_tree_size(udid: str) -> dict:
    r = subprocess.run(["maestro", "--device", udid, "hierarchy"],
                       capture_output=True, text=True)
    raw = r.stdout
    body = raw[raw.find("{"):]
    nbytes = len(body)
    # 粗略 token 估算: ~3.5 字符/token
    return {"bytes": nbytes, "approx_tokens": round(nbytes / 3.5)}
```

- [ ] **Step 2: 跑基线**

Run:
```bash
.venv/bin/python -c "from tfgui.bench.runners import bench_maestro_hierarchy, maestro_tree_size; import os; u=os.environ.get('TFGUI_UDID','D0B71B33-9506-4D9A-BCC5-DDAD6EDAEADA'); print(bench_maestro_hierarchy(u)); print(maestro_tree_size(u))"
```
Expected: mean ~3700-5700ms；bytes ~90-140KB；approx_tokens ~26K。记下。

- [ ] **Step 3: Commit**

```bash
git add src/tfgui/bench/runners.py
git commit -m "feat: Maestro hierarchy 基线测量"
```

---

### Task 3.2: idb AX 延迟 + 坐标单位确认

**Files:**
- Modify: `src/tfgui/bench/runners.py`

- [ ] **Step 1: 加 idb AX runner**

追加：
```python
def bench_idb_ax(be: SimulatorBackend) -> dict:
    return measure(be.read_ax_idb, n=10)
```

- [ ] **Step 2: 跑测量 + 人工核对坐标单位**

Run:
```bash
.venv/bin/python -c "from tfgui.device.simulator import SimulatorBackend as S; from tfgui.bench.runners import bench_idb_ax; be=S(); print(bench_idb_ax(be))" || echo "idb AX 不可用 -> 记录风险, 用 Maestro 基线"
```
Expected（成立）：mean ≪ 4000ms（idb 直读应数百 ms）。**对照截图分辨率（1206×2622）判断 idb frame 是 point 还是 pixel**：若某元素 frame 最大值 ~402×874 则是 point（需 ×3）；若 ~1206×2622 则是 pixel。把结论写进 `simulator.py` 注释并在报告记录。
**若 idb AX 失败**：在报告标"idb AX 在 iOS 26 不可用"，AX 主路径回退留待 M2（自建调优 XCTest runner）。

- [ ] **Step 3: Commit**

```bash
git add src/tfgui/bench/runners.py src/tfgui/device/simulator.py
git commit -m "feat: idb AX 延迟测量 + 坐标单位确认"
```

---

### Task 3.3: AX 质量对比报告片段

**Files:**
- Modify: `src/tfgui/bench/runners.py`

- [ ] **Step 1: 加质量对比 runner（复用 Task 1.3 的统计）**

追加：
```python
from tfgui.axtree import parse_maestro, flatten, dedup, quality_stats

def maestro_ax_quality(udid: str) -> dict:
    r = subprocess.run(["maestro", "--device", udid, "hierarchy"],
                       capture_output=True, text=True)
    body = r.stdout[r.stdout.find("{"):]
    tree = parse_maestro(_json.loads(body))
    nodes = flatten(tree)
    stats = quality_stats(nodes)
    stats["after_dedup"] = len(dedup(nodes))
    return stats
```

- [ ] **Step 2: 跑**

Run:
```bash
.venv/bin/python -c "from tfgui.bench.runners import maestro_ax_quality; import os; print(maestro_ax_quality(os.environ.get('TFGUI_UDID','D0B71B33-9506-4D9A-BCC5-DDAD6EDAEADA')))"
```
Expected: 打印 total/with_text/max_depth/glyph_icons/dup_labels/after_dedup。记下。

- [ ] **Step 3: Commit**

```bash
git add src/tfgui/bench/runners.py
git commit -m "feat: AX 质量对比 (信噪比/重复/图标乱码)"
```

---

## Phase 4 — 注入 + hit-test 通道（RN 验证核心）

### Task 4.1: 注入落地验证（点 TitanLog 已知元素，diff 确认）

**Files:**
- Modify: `src/tfgui/bench/runners.py`
- Test: `tests/test_inject.py`（`@pytest.mark.device`）

- [ ] **Step 1: 加注入+延迟 runner**

追加：
```python
from tfgui.types import Point
from PIL import Image
import io as _io
from tfgui.imaging import changed_ratio

def bench_tap_latency(be: SimulatorBackend, p: Point) -> dict:
    return measure(lambda: be.tap(p), n=10)

def tap_lands(be: SimulatorBackend, p: Point) -> dict:
    """点一下并验证屏幕是否变化 (动作落地)。"""
    before = Image.open(_io.BytesIO(be.capture().pixels_png))
    be.tap(p)
    import time; time.sleep(0.4)
    after = Image.open(_io.BytesIO(be.capture().pixels_png))
    return {"changed_ratio": round(changed_ratio(before, after), 4)}
```

- [ ] **Step 2: 写 device 测试（点一个可导航元素，期望屏幕变化）**

`tests/test_inject.py`:
```python
import pytest
from tfgui.device.simulator import SimulatorBackend
from tfgui.types import Point
from tfgui.bench.runners import tap_lands

@pytest.mark.device
def test_tap_changes_screen():
    """点 TitanLog 一个可导航元素 (坐标在执行前据真实截图填写)。"""
    be = SimulatorBackend()
    # TODO(执行者): 用 fixtures/titanlog_home.png 选一个会导航的元素的像素中心
    target = Point(603, 1100)  # 占位坐标, 执行时据真实截图替换为可点元素
    res = tap_lands(be, target)
    assert res["changed_ratio"] > 0.02  # 屏幕确有变化 = 动作落地
```
> 执行者据 `fixtures/titanlog_home.png` 把 `target` 换成一个明确会导航/展开的元素中心（如某 tab 或卡片）。这是 M1 唯一需要人工填坐标处。

- [ ] **Step 3: 跑测试**

Run: `.venv/bin/pytest tests/test_inject.py -v -m device`
Expected: PASS（屏幕变化）。若注入无效（iOS26 HID 问题）→ 记录风险，回退 `xcrun simctl` 或 XCTest tap。

- [ ] **Step 4: 跑 tap 延迟**

Run:
```bash
.venv/bin/python -c "from tfgui.device.simulator import SimulatorBackend as S; from tfgui.bench.runners import bench_tap_latency; from tfgui.types import Point; print(bench_tap_latency(S(), Point(100,100)))"
```
Expected: mean 数十 ms（远低于含等待的 XCTest）。记下。

- [ ] **Step 5: Commit**

```bash
git add src/tfgui/bench/runners.py tests/test_inject.py
git commit -m "feat: 注入落地验证 + tap 延迟测量"
```

---

### Task 4.2: hit-test 探测 vs AX frame（RN 合并元素）

**Files:**
- Create: `src/tfgui/bench/locate_compare.py`

- [ ] **Step 1: 实现 hit-test 探测对比**

`src/tfgui/bench/locate_compare.py`:
```python
from __future__ import annotations
from tfgui.device.simulator import SimulatorBackend
from tfgui.types import Point

def hittest_vs_axframe(be: SimulatorBackend, p: Point) -> dict:
    """对一个候选点: idb hit-test 返回的元素 vs 该点是否落在某 AX frame 内。"""
    hit = be.hit_test(p)
    try:
        ax = be.read_ax_idb()
        containing = [n for n in ax if n.frame_px and n.frame_px.contains(p)]
        # RN 合并: 多个嵌套 frame 都包含该点 -> len>1 即合并/嵌套信号
        ax_info = {"containing_count": len(containing),
                   "innermost_label": containing[-1].label if containing else None}
    except RuntimeError:
        ax_info = {"error": "idb ax unavailable"}
    return {"hit_test": hit.get("AXLabel") if hit else None, "ax": ax_info}
```

- [ ] **Step 2: 在合并元素上跑（执行者选 RN 嵌套按钮点）**

Run:
```bash
.venv/bin/python -c "from tfgui.device.simulator import SimulatorBackend as S; from tfgui.bench.locate_compare import hittest_vs_axframe; from tfgui.types import Point; print(hittest_vs_axframe(S(), Point(603, 1100)))"
```
Expected: 观察 hit-test 返回的元素 vs `containing_count`。`containing_count>1` 即证实 RN 嵌套/合并；hit-test 给出真实命中者。记录到报告。

- [ ] **Step 3: Commit**

```bash
git add src/tfgui/bench/locate_compare.py
git commit -m "feat: hit-test 探测 vs AX frame (RN 合并验证)"
```

---

## Phase 5 — Grounder 选型

### Task 5.1: GrounderService + 坐标解析

**Files:**
- Create: `src/tfgui/grounding/__init__.py`
- Create: `src/tfgui/grounding/parse.py`
- Create: `src/tfgui/grounding/service.py`
- Test: `tests/test_grounding_parse.py`

- [ ] **Step 1: 写坐标解析失败测试（含 0-1000 归一化处理）**

`tests/test_grounding_parse.py`:
```python
from tfgui.grounding.parse import parse_point

def test_parse_xml_point():
    assert parse_point("<point>520, 880</point>", (1206, 2622)) == (520, 880)

def test_parse_normalized_0_1000():
    # 归一化坐标 -> 像素 (头号失败点: 必须按 size 反归一化)
    px = parse_point("(500, 500)", (1000, 2000), normalized=True)
    assert px == (500, 1000)

def test_parse_json_xy():
    assert parse_point('{"x": 100, "y": 200}', (1206, 2622)) == (100, 200)
```

- [ ] **Step 2: 跑确认失败**

Run: `.venv/bin/pytest tests/test_grounding_parse.py -v`
Expected: FAIL

- [ ] **Step 3: 实现**

`src/tfgui/grounding/__init__.py`: （空）

`src/tfgui/grounding/parse.py`:
```python
from __future__ import annotations
import json, re

_NUMS = re.compile(r"-?\d+\.?\d*")

def parse_point(text: str, size_px: tuple[int, int], normalized: bool = False) -> tuple[int, int]:
    """从 VLM 输出抽取一个点。normalized=True 表示输出是 0-1000 归一化坐标。"""
    try:
        obj = json.loads(text)
        if isinstance(obj, dict) and "x" in obj and "y" in obj:
            x, y = float(obj["x"]), float(obj["y"])
            return _denorm(x, y, size_px, normalized)
    except Exception:
        pass
    nums = [float(n) for n in _NUMS.findall(text)]
    if len(nums) < 2:
        raise ValueError(f"无法从输出解析坐标: {text!r}")
    return _denorm(nums[0], nums[1], size_px, normalized)

def _denorm(x: float, y: float, size_px, normalized: bool) -> tuple[int, int]:
    if normalized:
        w, h = size_px
        return (round(x / 1000 * w), round(y / 1000 * h))
    return (round(x), round(y))
```

- [ ] **Step 4: 跑确认通过**

Run: `.venv/bin/pytest tests/test_grounding_parse.py -v`
Expected: `3 passed`

- [ ] **Step 5: 实现 GrounderService（无单测，device/slow）**

`src/tfgui/grounding/service.py`:
```python
from __future__ import annotations
import time
from mlx_vlm import load, generate
from mlx_vlm.prompt_utils import apply_chat_template
from mlx_vlm.utils import load_config
from tfgui.grounding.parse import parse_point

GROUND_PROMPT = ("定位与以下描述最匹配的可点击 UI 元素，只输出其中心点像素坐标，"
                 "格式 (x, y)，不要解释。描述：{desc}")

class GrounderService:
    def __init__(self, model_id: str, normalized_output: bool = False):
        self.model_id = model_id
        self.normalized = normalized_output
        self.model, self.processor = load(model_id)
        self.config = load_config(model_id)

    def locate(self, image_path: str, desc: str, size_px: tuple[int, int],
               max_tokens: int = 64) -> dict:
        prompt = apply_chat_template(self.processor, self.config,
                                     GROUND_PROMPT.format(desc=desc), num_images=1)
        t = time.perf_counter()
        out = generate(self.model, self.processor, prompt, [image_path],
                       max_tokens=max_tokens, verbose=False)
        latency_ms = round((time.perf_counter() - t) * 1000, 1)
        text = out if isinstance(out, str) else out[0]
        try:
            x, y = parse_point(text, size_px, normalized=self.normalized)
        except ValueError:
            return {"point": None, "raw": text, "latency_ms": latency_ms}
        return {"point": (x, y), "raw": text, "latency_ms": latency_ms}
```

- [ ] **Step 6: Commit**

```bash
git add src/tfgui/grounding/ tests/test_grounding_parse.py
git commit -m "feat: GrounderService + 坐标解析 (含 0-1000 归一化)"
```

---

### Task 5.2: 三候选 grounder 实测延迟

**Files:**
- Create: `scripts/bench_grounders.py`

- [ ] **Step 1: 写多模型对比脚本**

`scripts/bench_grounders.py`:
```python
"""对若干候选 grounder 在 TitanLog 截图上测延迟 + 输出坐标。"""
import sys
from tfgui.grounding.service import GrounderService

# 候选 (model_id, 输出是否归一化)。UI-Venus/Holo1.5 若 mlx-community 无现成,
# 先用 mlx_vlm.convert 转换 (见 README), 这里列已知可达的 + 目标。
CANDIDATES = [
    ("mlx-community/Qwen2.5-VL-7B-Instruct-4bit", False),  # 基线
    # ("mlx-community/Holo1.5-7B-4bit", True),             # 目标: 需转换/确认
    # ("mlx-community/UI-Venus-8B-4bit", True),            # 目标
]
IMG = "fixtures/titanlog_home.png"
DESC = sys.argv[1] if len(sys.argv) > 1 else "累计记录"
SIZE = (1206, 2622)

for mid, norm in CANDIDATES:
    try:
        g = GrounderService(mid, normalized_output=norm)
        r = g.locate(IMG, DESC, SIZE)
        print(f"{mid}: point={r['point']} latency={r['latency_ms']}ms raw={r['raw'][:60]!r}")
    except Exception as e:
        print(f"{mid}: FAILED {e}")
```

- [ ] **Step 2: 跑对比**

Run: `.venv/bin/python scripts/bench_grounders.py "累计记录"`
Expected: 每个模型打印 point + latency。基线应输出一个合理坐标。
> 转换目标模型（如需）：`.venv/bin/python -m mlx_vlm.convert --hf-path <hf-repo> -q`，成功后取消 CANDIDATES 注释重跑。

- [ ] **Step 3: Commit**

```bash
git add scripts/bench_grounders.py
git commit -m "feat: 多候选 grounder 延迟对比脚本"
```

---

## Phase 6 — 四法定位对比 + 基准报告

### Task 6.1: 标注 GT + 四法命中率对比

**Files:**
- Create: `fixtures/titanlog_targets.json`
- Modify: `src/tfgui/bench/locate_compare.py`

- [ ] **Step 1: 标注若干目标的 GT bbox**

`fixtures/titanlog_targets.json`（执行者据真实截图标注 ≥5 个目标，含 ≥1 个 RN 嵌套按钮、≥1 个图标按钮、≥1 个文本元素）：
```json
[
  {"desc": "累计记录", "gt_bbox_px": [165, 615, 213, 132], "kind": "text"},
  {"desc": "调整目标计划按钮", "gt_bbox_px": [60, 1260, 1086, 42], "kind": "nested"},
  {"desc": "会员权益图标", "gt_bbox_px": [1000, 960, 72, 72], "kind": "icon"}
]
```
> 上为示例坐标，执行者用截图工具据 `fixtures/titanlog_home.png` 校准。

- [ ] **Step 2: 实现四法对比**

在 `locate_compare.py` 追加：
```python
import json
from tfgui.types import Rect, Point

def _center_in_gt(p, gt: list[float]) -> bool:
    return Rect(*gt).contains(Point(*p))

def four_way_compare(be, grounder, targets_path: str, image_path: str,
                     size_px: tuple[int, int]) -> list[dict]:
    targets = json.load(open(targets_path))
    rows = []
    ax = []
    try:
        ax = be.read_ax_idb()
    except RuntimeError:
        pass
    for t in targets:
        gt = t["gt_bbox_px"]
        gt_center = Rect(*gt).center()
        # 1) AX frame 中心: 找 label 含 desc 的 AX 节点
        ax_hit = next((n for n in ax if t["desc"][:4] in (n.label or "")), None)
        ax_pt = ax_hit.frame_px.center() if (ax_hit and ax_hit.frame_px) else None
        # 2) hit-test 在 GT 中心
        ht = be.hit_test(gt_center)
        # 3) 视觉 grounder
        g = grounder.locate(image_path, t["desc"], size_px)
        vpt = g["point"]
        rows.append({
            "desc": t["desc"], "kind": t["kind"],
            "ax_center_hit": _center_in_gt((ax_pt.x, ax_pt.y), gt) if ax_pt else None,
            "hittest_label": ht.get("AXLabel") if ht else None,
            "vision_hit": _center_in_gt(vpt, gt) if vpt else False,
            "vision_latency_ms": g["latency_ms"],
        })
    return rows
```

- [ ] **Step 3: 跑四法对比**

Run:
```bash
.venv/bin/python -c "
from tfgui.device.simulator import SimulatorBackend as S
from tfgui.grounding.service import GrounderService
from tfgui.bench.locate_compare import four_way_compare
g = GrounderService('mlx-community/Qwen2.5-VL-7B-Instruct-4bit')
rows = four_way_compare(S(), g, 'fixtures/titanlog_targets.json', 'fixtures/titanlog_home.png', (1206,2622))
import json; print(json.dumps(rows, ensure_ascii=False, indent=2))
"
```
Expected: 每个目标一行四法结果。预期 nested/icon 上 AX 中心命中率低、视觉/hit-test 更好——即 spec 的核心论点验证。

- [ ] **Step 4: Commit**

```bash
git add src/tfgui/bench/locate_compare.py fixtures/titanlog_targets.json
git commit -m "feat: 四法定位命中率对比"
```

---

### Task 6.2: 汇总基准报告

**Files:**
- Create: `src/tfgui/bench/report.py`
- Create: `scripts/run_m1_bench.py`
- Create: `docs/research/m1-benchmark.md`（产物）

- [ ] **Step 1: 实现报告汇总脚本**

`src/tfgui/bench/report.py`:
```python
from __future__ import annotations

def render_markdown(data: dict) -> str:
    lines = ["# M1 基准报告 (自动生成)\n"]
    lines.append("## 延迟预算 (实测)\n")
    lines.append("| 阶段 | 实测 mean | p50 | min-max |")
    lines.append("|---|---|---|---|")
    for name, m in data.get("latency", {}).items():
        if m:
            lines.append(f"| {name} | {m['mean_ms']}ms | {m['p50_ms']}ms | {m['min_ms']}-{m['max_ms']}ms |")
    lines.append("\n## AX 质量\n")
    q = data.get("ax_quality", {})
    for k, v in q.items():
        lines.append(f"- {k}: {v}")
    lines.append("\n## 四法定位对比\n")
    lines.append("| 目标 | 类型 | AX中心命中 | hit-test | 视觉命中 | 视觉延迟 |")
    lines.append("|---|---|---|---|---|---|")
    for r in data.get("locate", []):
        lines.append(f"| {r['desc']} | {r['kind']} | {r['ax_center_hit']} | "
                     f"{r['hittest_label']} | {r['vision_hit']} | {r['vision_latency_ms']}ms |")
    lines.append("\n## 风险通道结论\n")
    for k, v in data.get("risks", {}).items():
        lines.append(f"- **{k}**: {v}")
    return "\n".join(lines)
```

`scripts/run_m1_bench.py`:
```python
"""一键跑全部 M1 测量并生成报告。idb/模型不可用的项标注跳过。"""
import json, os
from tfgui.device.simulator import SimulatorBackend
from tfgui.bench import runners
from tfgui.bench.report import render_markdown

udid = os.environ.get("TFGUI_UDID", "D0B71B33-9506-4D9A-BCC5-DDAD6EDAEADA")
be = SimulatorBackend(udid)
data = {"latency": {}, "ax_quality": {}, "locate": [], "risks": {}}

data["latency"]["capture_png"] = runners.bench_capture(be)
data["latency"]["maestro_hierarchy"] = runners.bench_maestro_hierarchy(udid)
try:
    data["latency"]["idb_ax"] = runners.bench_idb_ax(be)
    data["risks"]["idb_ax"] = "可用"
except Exception as e:
    data["risks"]["idb_ax"] = f"不可用: {e}"
data["ax_quality"] = runners.maestro_ax_quality(udid)

md = render_markdown(data)
open("docs/research/m1-benchmark.md", "w").write(md)
print(md)
print("\n>> 四法定位对比请单独跑 Task 6.1 脚本后手工并入报告。")
```

- [ ] **Step 2: 跑一键基准生成报告**

Run: `.venv/bin/python scripts/run_m1_bench.py`
Expected: 生成 `docs/research/m1-benchmark.md`，含真实延迟表 + AX 质量 + 风险结论。手工把 Task 6.1 的四法结果、Task 5.2 的 grounder 选型、Task 2.2 的 JPEG/流式数据并入。

- [ ] **Step 3: 写结论段（人工）**

在 `docs/research/m1-benchmark.md` 末尾补"M1 结论"：① 单步(AX 命中)实测延迟 vs Maestro 倍数；② 4 条风险通道各自成立/回退；③ grounder 主力定型；④ 是否达成 spec §14 验收标准。

- [ ] **Step 4: Commit + 推送**

```bash
git add src/tfgui/bench/report.py scripts/run_m1_bench.py docs/research/m1-benchmark.md
git commit -m "feat: M1 一键基准 + 报告产物"
git push -u origin m1-latency-benchmark
```

---

## Self-Review 结果（已核对 spec）

- **Spec 覆盖**：延迟基准(§11→Phase2/3/4)、四法定位(§7.4→Task6.1)、四风险通道(§15→Task0.2/2.x/3.2/4.1/4.2)、grounder 选型(§10→Phase5)、AX 质量(§1→Task1.3/3.3)、坐标统一(§7.2→Task1.2)、动作落地度量(§13→Task4.1)均有对应任务。M2/M3 不在本计划范围（按 spec 里程碑切分）。
- **占位符**：仅两处刻意保留的"执行者据真实截图填坐标"（Task4.1 target、Task6.1 GT bbox）——这是物理上必须由真实界面校准的数据，已显式标注，非代码占位。
- **类型一致**：`SimulatorBackend.read_ax_idb/hit_test/tap/capture`、`Frame.pixels_png/size_px/scale`、`parse_point(text,size_px,normalized)`、`GrounderService.locate(image_path,desc,size_px)` 在各 Task 间签名一致。
- **已知前提风险**：idb 在 iOS 26 的可用性（Task0.2 首验），失败有回退且不阻塞其余任务。
