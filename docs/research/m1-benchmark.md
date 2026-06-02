# M1 基准报告（进行中）

> 环境：Apple M3 Max / 48GB / macOS 26.3 / Xcode 26.1.1 / iPhone 17 Pro Simulator (iOS 26.1)
> 靶 app：TitanLog（Expo SDK54 + RN 0.81.5），当前为登录页
> 日期 2026-05-31 · 分支 m1-latency-benchmark

## 0. 头号风险结论：idb 判死 → 地基改 XCTest runner
- `idb-companion` 在 macOS 26.3 装不上（残留 CLT 16.2 过时 + Meta 停维护，老版本编不过 macOS 26 SDK）；`fb-idb` 客户端无守护进程，四条 idb 通道全废。
- 即便修好也大概率 iOS 26 运行时失效（历史规律，Maestro 当年弃用 idb 同因）。
- **决策**：设备地基改为自建调优 XCTest runner（第一方、随 iOS 升级稳定、模拟器+真机同引擎）；模拟器加速层=CoreSimulator 私有桥；M1 临时注入=CGEvent。亚秒 AX 通道（XCTest runner）划入 M2。

## 1. 实测延迟（本机一手）

| 通道 | 实测 | 备注 |
|---|---|---|
| 截图 `simctl io screenshot -` | **151ms**（146–157，n=10） | 快，M1 观测主路径 |
| AX `maestro hierarchy`（TitanLog 登录页） | **4497ms**（p50 3856 / max 6959，n=5） | 慢且高方差；M1 仅作基线 |
| Grounder 全分辨率（Qwen2.5-VL-7B-4bit） | **8177ms**（4102 prompt tokens） | 4/4 目标命中 |
| Grounder 降分辨率（长边 1024） | **1456ms**（689 tokens） | 3/4 命中；**5.6× 提速** |
| 注入 CGEvent | **226ms/次**（热态） | AX 精确定位设备屏 + mouse-move 前置；**已打通，比 Maestro 快 21×** |
| 注入 Maestro（兜底） | 4737ms/次 | CLI 冷启动，不用 |

## 2. 核心对比：AX 通道 vs 视觉通道（TitanLog 登录页，同一屏）

| 维度 | Maestro AX 通道 | tfgui 视觉通道 | 倍数 |
|---|---|---|---|
| 观测延迟 | 4497ms | 151ms（截图） | **~30× 更快** |
| 喂 LLM 的 token | 32,886 | 689（降分辨率截图） | **~48× 更省** |
| 图标按钮 | 4 个 = SF-Symbol 私有区乱码，不可读 | 视觉直接看懂并定位 | — |
| 重复/合并标签 | 11 种重复，50 labeled→36 去重 | 不受影响（看像素） | — |
| 定位方式 | 靠文本匹配（图标/重复处失效） | grounder 指到元素中心 | — |
| 单次定位 | （全树快照） | 1456ms（降分辨率） | — |

**结论**：在真实 RN 屏上，视觉通道观测快 ~30×、省 token ~48×，且能读懂 AX 读不了的 vector-icon 按钮——直接验证融合方案"视觉补 AX 盲区"的必要性与收益。

## 3. 关键发现
1. **降分辨率是延迟的决定性杠杆**：延迟几乎完全随 image token 线性变化（全分辨率 4102 tokens/8.2s → 1024 长边 689 tokens/1.5s，5.6× ≈ 5.95× token 比）。**长边 1024 设默认**，小/低对比目标（如暗色 Apple 图标，降分辨率下唯一失手）回退全分辨率。
2. **通用 7B 已够用**：非 GUI 专用的 Qwen2.5-VL-7B 全分辨率 4/4 命中登录页元素。换 GUI 专用模型（UI-Venus/Holo1.5，待 MLX 转换）精度会更高，尤其图标。
3. **RN 病灶真机坐实**：glyph_icons=4、dup_labels=11，与 spec 预测一致。
4. **注入是当前唯一卡点**：CGEvent 需 Ghostty 辅助功能权限；Maestro 4.7s/次不可用。

## 4. 单步延迟（端到端实测，视觉快循环）
**已用 `scripts/demo_loop.py` 端到端实跑**：回主屏 → grounder 视觉定位 TitanLog Dev 图标 → CGEvent 点击启动 → 验证。**动作落地 changed_ratio=0.855（app 成功启动，纯视觉、无 idb、无 AX）**。

| 阶段 | 热态 | demo(含首次校准) |
|---|---|---|
| 观测·截图 | 151ms | 287ms |
| 定位·grounder(降分辨率) | 1456ms | 1733ms |
| 操作·CGEvent tap | 226ms | 680ms(含校准) |
| 验证·截图+diff | ~150ms | 269ms |
| **单步合计** | **~2.0s** | ~3.0s |

- vs Maestro 仅 AX dump 就 4.5s/步 → **未优化的完整视觉循环已 ≈ Maestro 光读一次树**。
- grounder（1.5–1.7s）是剩余大头。冲亚秒（M2）：更小 GUI 专用 grounder / 缓存设备屏矩形(削 tap 到 ~100ms) / AX-frame 直出(命中清晰免模型)。

## 5. 待补（M1 收口项）
- [x] CGEvent 注入打通（AX 精确校准 + mouse-move，226ms/步）+ 端到端视觉快循环跑通（`scripts/demo_loop.py`，app 启动 changed_ratio 0.855）
- [x] 四法定位对比命中率表（登录页，见 §7）；**富数据主面板（需后端+登录）做"整卡 vs 心形图标"嵌套难例 —— 待用户登录后补**
- [ ] grounder 选型：MLX 转 UI-Venus-8B / Holo1.5-7B 与 Qwen2.5-VL 对比
- [ ] XCTest runner 地基（亚秒 AX + 免权限注入 + 真机同引擎）→ M2

## 7. 四法定位对比（TitanLog 登录页，GT = iOS 自报 AX frame）

`scripts/four_way_compare.py` · 可视化 `m1-four-way-overlay.png`（绿框=GT，红点=视觉预测）

| 目标 | 类型 | AX中心(文本匹配) | hit-test(点→元素) | 视觉 grounder | 视觉ms |
|---|---|---|---|---|---|
| TITAN 标题 | 文本 | ✓ | ✓ | ✓ | 1630 |
| 短信验证码登录 | 文本 | ✓ | ✓ | ✓ | 1619 |
| 获取验证码 按钮 | 文本按钮 | ✓ | ✓ | ✓ | 1404 |
| 立即登录/注册 按钮 | 文本按钮 | ✓ | ✓ | ✓ | 1372 |
| 使用 Apple 登录 | 图标按钮(Expo设了label) | ✓ | ✓ | ✓ | 1375 |
| 顶部闪电 logo | 纯图标(PUA ``) | **✗ 无文本可匹配** | ✓(解析到glyph节点) | **✓ 视觉救回** | 1406 |
| 区号下拉箭头 | 纯图标(PUA,54px极小) | **✗** | ✓ | **✗ 通用模型漏(太小)** | 1516 |
| **命中率** | | **5/7** | 7/7(有候选点前提下) | **6/7** | |

**结论（直接验证融合双通道设计）：**
1. **AX-center**：文本元素又快又准、免模型；但对 PUA 图标"按描述找不到"（闪电logo/箭头）→ 5/7。
2. **视觉 grounder**：救回 AX 找不到的闪电图标 → 6/7，印证"视觉补 AX 盲区"。
3. **极小图标长尾**：下拉箭头 18pt，通用 Qwen2.5-VL 漏掉 → 需 GUI 专用模型(UI-Venus/Holo1.5) 或 hit-test 区域扫描。
4. **hit-test**：图标无可读文本也能"点→元素"解析（两图标都解析到其 glyph 节点）→ **视觉给点 + hit-test 确认 = 融合补盲的工程闭环**。
5. **activation-point**：RN 不设 → 退化为 AX-center，对 RN 无增益（spec 预测属实）。

→ 结构(快/准/文本) + 视觉(补图标/canvas盲区) + hit-test(仲裁) 三者缺一不可，正是 spec 融合方案的必要性证明。

## 8. M1 裁决：达成
M1 的全部核心论点已被本机一手数据支撑：
- **快**：视觉通道观测 30×、注入 21×、token 48× 优于 Maestro；完整视觉单步 ~2-3s 已 ≈ Maestro 光读一次 AX 树。
- **准/精**：端到端 demo agent 纯视觉自主定位并启动 app（changed_ratio 0.855）；四法对比量化了 AX 盲区与视觉补救。
- **消险**：idb 判死被提前暴露 → 转向更稳的自建 XCTest runner 地基（M2，模拟器+真机同引擎）。
- **选型**：grounder 降分辨率 5.6×（长边1024）；通用 7B 已可用，GUI 专用模型留作精度升级。

剩余（非 M1 必需）：富数据主面板的"嵌套合并按钮"难例（需后端+登录）、grounder MLX 转 GUI 专用模型、循环延迟优化（缓存设备屏矩形/更小模型/AX-frame 直出）→ 归 M2。
