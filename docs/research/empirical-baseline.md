# iOS GUI Harness — 一手实测基线 (Empirical Baseline)

> 测量环境：Apple M3 Max / 16 CPU 核 / 40 GPU 核 / 48GB 统一内存 / macOS 26.3 / Xcode 26.1.1
> 目标设备：iPhone 17 Pro Simulator (iOS 26.1, UDID D0B71B33...)，运行 app "TitanLog Dev"
> 工具：Maestro 2.1.0
> 测量日期：2026-05-29

## 1. 观测路径延迟（每步成本）

| 路径 | 平均延迟 | 范围 | 备注 |
|---|---|---|---|
| 截图 simctl io screenshot (PNG) | **169ms** | 162–183ms | 含 PNG 编码 + 文件 IO + 进程启动 |
| 层级树 maestro hierarchy (热态) | **3862ms** | 3633–4405ms | 含 maestro CLI(JVM) 启动 + HTTP 往返 + 全树快照 + 序列化 |

**结论：结构观测比视觉观测慢约 23×。** 这是 Maestro "不够高效" 的根本来源。
注意：~4s 中含 maestro CLI(JVM) 冷启动开销；若改用常驻驱动 + 直连，理论可大幅下降，但当前工具形态下用户实际承受的就是 ~4s/步。

## 2. AX 树质量问题（信噪比 / 精度）

针对 TitanLog 主屏一次 dump（127–139KB JSON）：

- **总节点 124，最大深度 26**（一个简单页面就嵌套 26 层）
- **仅 58% 节点带语义文本**，其余是空属性容器（纯结构噪声）
- **标签重复：29 种标签出现 ≥2 次**（容器与其 label 子节点报同一文本）→ LLM/匹配易混淆
- **稳定标识符几乎没有：124 节点仅 1 个有 resource-id** → 跨帧重定位只能靠文本/坐标，二者皆脆（精度杀手）
- **图标按钮 = 私有区 Unicode 乱码：5 个节点**含 SF Symbol 字形（如 ``、``）→ 纯图标按钮在 AX 文本里不可读（iOS 特有 grounding 失效模式）
- **坐标是 point 不是 pixel**：bounds 上限 402×874，截图像素 1206×2622 → **3× 缩放**，AX 坐标与截图像素需显式换算（坐标精度隐患）

## 3. 可用的更快底层通道（待深挖）

- `xcrun simctl io <udid> recordVideo --codec=h264` → **流式 H.264 录屏**，比逐帧截图延迟更低（持续观测的候选路径）
- `xcrun simctl io <udid> enumerate --poll` / `poll` → IO 端口事件轮询
- 未装但相关：idb (gRPC 直连)、pymobiledevice3 (RemoteXPC/tunneld, 真机)、WebDriverAgent 直驱

## 4. 直接推导出的设计约束

1. **绝不能每步全量 dump 层级树**（~4s 不可接受）。要么常驻驱动 + 增量 diff，要么视觉优先 grounding。
2. **截图(170ms)快得多** → 视觉路径在延迟上有先天优势；本地 VLM grounding 是否能补上 170ms+ 推理 ≤ AX 的 4s，是核心调研问题。
3. **AX 树需后处理**：扁平化、去重、解析 SF Symbol 名、point→pixel 换算，才能给模型用。
4. **稳定标识符缺失** → 跨帧元素重定位必须设计（指纹/模糊匹配/视觉模板）。
5. **图标按钮 AX 不可读** → 纯结构方案有覆盖盲区，视觉兜底是刚需（印证混合架构方向）。
