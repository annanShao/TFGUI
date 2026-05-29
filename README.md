# endpoint_gui_harness

> 一个**又快、又准、又精**的 iOS GUI agent harness —— 让 LLM agent 像人一样高效操控 iOS 原生 app（computer-use 式）。

## 这是什么

现有工具（Maestro / Appium 一类）对 LLM agent 操控 iOS **不够快、不够准、不够精**，且是结构性病因：每步要 ~4 秒全树无障碍快照、坐标盲点注入、无动作验证。本项目从**第一性原理**重构这套能力。

本机实测对照（M3 Max + iPhone 17 Pro 模拟器）：

| 观测路径 | 延迟 |
|---|---|
| `maestro hierarchy`（全树 AX 快照） | ~4000ms |
| 截图（simctl PNG） | ~170ms |
| Apple Vision OCR | ~13ms |

## 核心理念

- **融合双通道感知**：以 iOS 第一方无障碍树（AX）的精确 frame 为骨架，视觉补其盲区（图标 / canvas / RN 合并元素）。
- **AX 知道点哪 + HID 精确点下去**：用无障碍树定位真实可点目标，用 OS 级 HID 事件注入（绕过慢路与坐标盲点）。
- **云 planner + 本地 grounder**：大模型稀疏规划，本地小 VLM（MLX）亚秒定位。
- **Flow 快路**：把规划好的流程固化，确定性重放，单步压到 ~150–250ms。
- **库为内核 + MCP 薄壳**：核心可编程，对外暴露 MCP 工具。

## 阶段模型

```
观测 → 理解 → 规划 → 定位 → 操作 → 验证   （+ Flow 层 / 自愈 / 缓存）
```

## 现状

📐 **设计阶段**。设计 spec 已完成并评审通过，下一步拆解 M1 实现计划。

- 设计规格：[`docs/superpowers/specs/2026-05-30-ios-gui-harness-design.md`](docs/superpowers/specs/2026-05-30-ios-gui-harness-design.md)
- 一手实测：[`docs/research/empirical-baseline.md`](docs/research/empirical-baseline.md)
- 调研综述（已对抗验证）：[`docs/research/synthesis.md`](docs/research/synthesis.md)

### 里程碑
- **M1** 极致单步延迟基准 + 高风险通道验证 + grounder 选型（RN-first）
- **M2** 模拟器全 6 段循环 + Flow 录制/重放
- **M3** 真机后端（RemoteXPC / on-device XCTest helper）

## 环境

Apple M3 Max / 48GB / macOS 26.3 / Xcode 26.1.1 / Python 3.12 / MLX。目标设备：iOS 26 模拟器（先）→ 真机。
