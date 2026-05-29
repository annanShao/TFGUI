# iOS GUI Harness 调研综述（已对抗验证）

> 来源：28-agent 深度调研工作流（14 调研 + 14 验证）+ 本机一手实测。
> 日期 2026-05-29。下列为已交叉验证的结论；标注 [修正] 的是验证阶段纠正过的数字。

## 一、为什么 Maestro/Appium "不快不准不精"——结构性病因（非配置问题）

1. **全量 AX 快照是元凶**：每次取层级/找元素，XCTest 都要把**整棵树**用 INT_MAX 深度+全属性序列化一遍；每读一次元素属性就**重新快照**一次。
2. **15 秒/元素的可见性陷阱**：WDA 计算自定义 `visible`/`accessible` 属性，遇到屏外/零尺寸元素会报错并**固定阻塞 15 秒**。一个列表能拖出几十秒。
3. **静默/动画等待写死**：quiescence 默认 10s、动画冷却 2s，无公开开关；Appium 靠 swizzle 私有方法绕过。
4. **60(实为 62)层深度上限** [修正]：超深 RN/Flutter 树会被折叠成一个 `XCUIElementTypeOther` → 深层 UI 对 Maestro/Appium **直接不可见**。
5. **Maestro 的 tap 是坐标盲点**：合成 HID 指针事件打绝对像素，**零元素命中校验** → "点了但没反应"（issue #2448）。
6. **传输是 DTX RPC over instruments**（非纯 HTTP），快照跨进程经无障碍守护进程序列化。
7. **本机实测**：`maestro hierarchy` ≈ **3.7–5.7s（高方差，热态不一定更快）** [修正]，~26K tokens / ~115 节点 / ~93KB（Settings 屏）；截图仅 **0.17s**；Apple Vision OCR 仅 **13ms(fast)/87ms(accurate)**。AX 比截图慢 ~25–35×，比快速 OCR 慢 ~330×。

## 二、关键反转认知（决定架构）

- **iOS 反转了 web 的 "vision vs a11y" 之争**：web 放弃 a11y 树因 DOM/ARIA 噪声大、token 重；但 **iOS 的 XCUITest 无障碍树是第一方、干净、带精确 frame 的语义图**。"text before pixels" 省 ~10× token，且 **AX 帧在场时可直接省掉 grounding 模型调用**。
- **AX 慢 ≠ AX 本质慢**：4s 是 WDA 的实现债（INT_MAX 深度 + visible 计算 + quiescence）。**调好的自定义快照（限深、禁 visible、禁 quiescence）或 host 侧 AXPTranslator 桥**理论上可把它打到亚秒。
- **模型推理才是延迟大头**：每步延迟 75–94% 在 LLM 规划/反思，截图+动作仅 2–6% [修正]。**优化重点是模型循环 + 重叠/缓存，不是把截图做得更快**。但注意：4s 的 AX dump 既不算"截图"也不算"模型"，是第三笔现有工具白付的成本，必须从关键路径上拿掉。
- **AX 的覆盖盲区**：图标按钮在 AX 里是 SF Symbol 私有区乱码（本机实测 5 个）；canvas/游戏/WebGL/自绘视图 AX 完全不可见 → **视觉兜底是刚需**。
- **坐标系不匹配是头号静默失败**：Qwen3-VL 在 SS-Pro 上若 0–1000 归一化处理错会**掉到 <2%**；本机 AX 是 point、截图是 pixel，差 **3×**。坐标映射必须严格统一。

## 三、模拟器 vs 真机（两套完全不同的底层）

- **模拟器（你当前状态）最快路径不是网络协议**：
  - 注入：直接写 Indigo HID 结构体到 CoreSimulator IO 端口（idb/FBSimulatorControl 已证）。`simctl` **没有任何 tap/HID 命令**。⚠️ iOS 26 坑[修正/单一来源]：5 参 HID 签名疑似在 iOS 26 失效/崩 backboardd，需 9 参经 digitizer target 0x32（仅一处 RE 来源，需本机验证）。
  - 捕获：零拷贝 IOSurface 帧缓冲 → 直喂 M3 媒体引擎 VideoToolbox（H.264/MJPEG 流），别用 `simctl io screenshot` 逐帧。
  - AX：CoreSimulator 的 `SimDevice.sendAccessibilityRequestAsync` → AXPTranslator 桥，**绕开 XCTest/WDA**（本机确认存在，但完整度/速度需实测）。
- **真机（iOS 17/18/26）是更慢的远程域**：lockdownd/TCP 被换成 **RemoteXPC over QUIC 隧道**，经 `tunneld` 访问；pymobiledevice3 是成熟的免越狱实现。RSD 端口 58783、SRP 假密码 000000 等[修正：细节属实但属次要]。
- **scrcpy 是延迟蓝本**：~35ms 级端到端、默认零视频缓冲、H.264 优先、单传输承载 push-server 视频 + 控制反向通道。iOS 无直接等价物 → 自建。

## 四、边缘 GUI grounding 模型选型（M3 Max 48GB / MLX 可跑，已验证）

> ScreenSpot-v2 已饱和（7B 普遍 91–94，无区分度）；**只有 ScreenSpot-Pro 仍有区分度**。

| 模型 | 参数 | 许可 | SS-Pro | 备注 |
|---|---|---|---|---|
| **UI-Venus-8B**(dense) | 8B | Apache-2.0 | **68.4** | 开源 ≤8B 中 Pro 最高；2B 版 57.7 |
| MolmoPoint-GUI-8B | 8B | Apache-2.0(全开) | 61.1 | 指针式，自带 verifier 重排 |
| **Holo1.5-7B** | 7B | Apache-2.0 | 57.94 | 最佳 acc/param；3B 版 51.49 |
| GTA1-7B | 7B | 开 | ~63 附近 | |
| **GUI-Owl-7B** | 7B | Qwen2.5-VL | (SSv2 92.8) | grounding+action 一体，AndroidWorld 66.4，MLX 4-bit 实跑 |
| Ferret-UI Lite | 3B | **未放权重** | 53.3 | Apple 原生 iOS 数据、on-device 设计，但**当前不可用** |
| (参照天花板) Claude Opus 4.8 CUA | 云 | 闭源 | 87.9 [修正] | 闭源 CUA 领先 ~84–88%，但云延迟 |

- **坐标自由的"指针/注意力头"grounding（GUI-Actor、MolmoPoint）在同参数下胜过坐标回归**，且重排 verifier 免费提精度。
- 吞吐[修正]：Qwen3-VL-8B ≈ 42 tok/s、4B ≈ 143 tok/s（M4 Max，视觉）；7B grounder 4-bit ≈ 5GB 显存、数十 tok/s。单次 grounding（截图入→坐标出）本机亚秒可达。
- **iOS 训练数据近乎空白**：开源 mobile 语料几乎全是 Android；iOS 图标/小目标 grounding 是长尾失败区（印证 SF Symbol 盲区）。跨平台迁移有损（Ferret-UI2 iPhone→Android 掉 ~20pt）。

## 五、架构与工程模式（已验证）

- **PLANNER+GROUNDER 拆分是高精度主流**：大推理模型出"元素文本描述"，小 grounding VLM 转精确像素坐标。比端到端更准、本地更快更省。端到端原生模型（UI-TARS-2，23B active/230B MoE）任务成功率最高但太大。
- **反思/验证回路必备**：对比动作前后截图确认"动作是否生效"，长程精度的关键。
- **多信号"动作落地"判定**：预期后置条件 + idle/quiescence + 有界截图/树 diff，**不要固定 sleep**（Maestro 痛点）。
- **自愈定位**：多属性指纹 + 置信度模糊回退，别用单一脆弱 locator。
- **加速手段**：观测 diff + 解析缓存 + pHash/SSIM 预过滤跳过未变区域；推理时与观测重叠；推测式 env fork 有 1.5–1.9× 端到端加速。
- **可借鉴代码库**：`mobile-mcp`（Apache-2.0/TS/iOS via WDA+native AX/~5.1k★，MCP 接口干净，但走 WDA 慢路）；`Mobile-Agent-v3` 的 Manager/Worker/Reflector/Notetaker 四角色分解是最佳上层参考。
- **iOS 26/Xcode 26**：新增 App Intents + Foundation Models 层，对"配合的 app"可作语义 ACT 总线，部分绕过像素级控制。

## 六、度量（无标准 iOS grounding benchmark，需自建）

- grounding 精度：预测中心落入 GT bbox（用 bbox/区域意图匹配，**别用 exact-point**，旧 AndroidControl ~30% 标签有缺陷）。
- 端到端任务成功：基于状态/后置条件，非截图匹配；报 mean±CI 多种子（temp=0 也有方差）。
- steps/task 单列；后期步骤约 3× 早期成本；图标/小目标用 best-of-N + judge 并发采样廉价提精度。
