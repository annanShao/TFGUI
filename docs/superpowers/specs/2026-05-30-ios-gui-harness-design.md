# iOS GUI Agent Harness — 设计规格 (Design Spec)

> 版本 v1 · 2026-05-30
> 一句话：为 LLM agent 构建一个**又快、又准、又精**的 iOS 原生 app 操控 harness（computer-use 式），从 React Native app + 模拟器起步，真机为一等公民目标。
> 配套证据：[`docs/research/empirical-baseline.md`](../../research/empirical-baseline.md)（本机一手实测）、[`docs/research/synthesis.md`](../../research/synthesis.md)（28-agent 调研综述）。

---

## 1. 背景与问题陈述

现有工具（Maestro/Appium 一类）对 LLM agent 操控 iOS **不够快、不够准、不够精**，且是**结构性病因**而非配置问题。本机一手实测（M3 Max + iPhone 17 Pro 模拟器 iOS 26.1 + RN app "TitanLog"）：

- **结构观测慢**：`maestro hierarchy`（= `XCUIApplication.snapshot()` 全树快照）**3.7–5.7s/次**（高方差），而截图仅 **0.17s**，Apple Vision OCR 仅 **13ms**。AX 比截图慢 ~25–35×。
- **AX 树信噪比差**：一屏 124 节点、深度 26、**仅 1 个有稳定标识符**、**29 种标签重复**、**5 个图标按钮是 SF Symbol 私有区乱码**、坐标是 point（与截图像素差 3×）。
- **Maestro 的 tap 是坐标盲点**：几何中心合成 HID，**零 hit-test 校验** → "点了没反应"。
- **RN 专属坑**：`accessible={true}` 把子元素合并成一个大框、子目标在 AX 树消失；`hitSlop` 让真实热区超出视觉边界；RN 不暴露 `accessibilityActivationPoint`。

根因（详见 synthesis）：全树快照 + 每元素 15s 可见性陷阱 + 写死 quiescence + DTX 跨进程序列化 + 坐标盲注入 + 无验证回路。

---

## 2. 目标与非目标

### 目标
- G1 **快**：把 **harness 机械开销**（观测+定位+操作+验证，AX 命中、**不含 planner**）压到 **<600ms/步**（对照 Maestro 仅观测就 ~4s）。Flow 重放（planner 不在环）**~150–250ms/步**。云 planner 的 LLM 延迟是独立的一笔（~1–5s），靠**稀疏调用 / 预编译 Flow** 摊薄，而非加速单次调用（见 §11 说明）。
- G2 **准**：在 RN 嵌套/合并 UI 上，把"点了没反应"压到可量化的低位（动作落地率指标）。
- G3 **精**：定位以"真实可点目标"为准（hit-test/视觉），而非声明的 AX frame 几何中心。
- G4 **通用**：不假设任何 app 配合（不依赖 testID/dev build），可操控任意 RN/原生 app。
- G5 **可复用**：库为内核 + MCP 薄壳；设备后端可插拔（模拟器 / 真机同接口）。
- G6 **Flow**：支持把流程"固化"后确定性快速重放（agent 自动生成或人手写）。

### 非目标（YAGNI）
- 不做 Android（本期）。
- 不做端到端原生大模型（UI-TARS-2 类 230B MoE）自训。
- 不依赖越狱。
- 不追求"零 planner 全本地"的极端形态（planner 走云，见决策 D2）。
- 不做可视化录制 IDE（本期 Flow 以数据结构 + 编程/JSON 为主）。

---

## 3. 核心设计决策（已与用户确认）

| # | 决策 | 选择 | 理由 |
|---|---|---|---|
| D1 | 设备范围 | **模拟器优先**，真机一等公民（M3 交付） | 模拟器有 in-process Indigo HID + IOSurface + AXPTranslator 超低延迟通道，最快证明架构；真机接口预留并复用模拟器回退工程 |
| D2 | 推理模型 | **云 planner（Claude）+ 本地 grounder（MLX）** | 规划质量最高且稀疏调用；定位高频、用本地小模型亚秒完成、省 token |
| D3 | 接口形态 | **库为内核 + MCP 薄壳** | 库便于极致延迟优化（流式/重叠/推测 fork）；MCP 壳对接 Claude 等客户端 |
| D4 | 感知方式 | **融合双通道**：AX 精确 frame 为骨架 + 视觉补盲区 | iOS AX 是第一方干净语义图（在场时省 grounding、零坐标误差），但有图标/canvas/合并盲区，视觉刚需兜底 |
| D5 | 首里程碑 | **极致单步延迟基准 + 风险通道验证 + grounder 选型** | 用数据证明架构，同时消除高风险假设 |
| D6 | 平台重点 | **RN-first**（TitanLog） | 用户 app 为 RN；RN 的合并/嵌套是最难场景，攻下它通用性最强 |
| D7 | testID | **不采用、不依赖** | 需改 app 代码，与 G4 通用目标冲突 |

---

## 4. 原理基础（地基，须清晰）

- **AX（Accessibility 无障碍树）** = iOS 为 VoiceOver 维护的、与可见 UI 并行的**机器可读语义树**。每节点含 `label/role/value/frame(point)/state`。第一方、语义化、带精确坐标。**读法**：真机仅特权进程（XCTest 宿主）可跨 app 读；模拟器宿主可经 CoreSimulator 的 **AXPTranslator 桥**直读。**盲区**：图标=SF Symbol 乱码、canvas/游戏不可见、RN 合并丢子目标、深树截断。
- **HID（Human Interface Device）** = OS 级输入事件抽象。一次触摸 = 一个 `IOHIDEvent`（坐标+phase+压力），经 `digitizer → backboardd → 前台 app → hit-test → 触发`。**注入** = 伪造 IOHIDEvent 喂进同一管线，app 不可区分。模拟器用内部 **Indigo** 消息格式（iOS 26 需 9 参 digitizer target 0x32）。**优势**：微秒级、零等待、真实；**代价**：只认坐标，正确坐标由 LOCATE 提供。
- **整套原理**：`AX 知道点哪 + HID 精确点下去 + 视觉补 AX 盲区 + hit-test 校验真实热区 + planner 决定点啥 + Flow 把想好的连着快跑`。

---

## 5. 系统架构与分层

```
┌──────────────────────────────────────────────────────────┐
│ MCP 薄壳 (mcp-shell)        暴露 tools 给 Claude/任意客户端  │
├──────────────────────────────────────────────────────────┤
│ Flow 层                                                     │
│   FlowRecorder(探索→固化)  FlowRunner(确定性快路, 漂移才回planner)│
├──────────────────────────────────────────────────────────┤
│ Orchestrator   Agentic ↔ Flow 切换 · 思考↔观测重叠 · 流水线  │
│   ├ PLAN   云 Claude (稀疏 / 预编译整条 flow)               │
│   ├ LOCATE 融合定位 (视觉⊕hit-test⊕AX frame⊕自愈)          │
│   └ VERIFY 后置条件 + pHash 稳定 + 区域 diff + 自愈          │
├──────────────────────────────────────────────────────────┤
│ Perception (OBSERVE + UNDERSTAND)                          │
│   StateBuilder: AX⊕视觉 → 干净语义状态                      │
│   坐标统一 · 去重 · SF Symbol 解析 · OCR · 缓存/diff/pHash   │
├──────────────────────────────────────────────────────────┤
│ GrounderService (常驻)  UI-Venus-1.5-30B-A3B via MLX-VLM   │
├──────────────────────────────────────────────────────────┤
│ DeviceBackend (抽象接口)                                    │
│   ├ SimulatorBackend [M1/M2]                               │
│   │    Capture(IOSurface/H.264) AXReader(AXPTranslator)    │
│   │    Injector(Indigo HID) HitTest(describe-point)        │
│   └ RemoteDeviceBackend [M3]                               │
│        RemoteXPC/tunneld · on-device XCTest helper         │
└──────────────────────────────────────────────────────────┘
```

每层单一职责、接口隔离、可独立测试。上层只依赖抽象接口（如 `DeviceBackend`），不依赖具体后端。

---

## 6. 接口契约（库的 API 边界）

> 语言：Python 内核。下列为契约草案，类型用伪代码表达。

### 6.1 数据结构

```python
Rect  = (x, y, w, h)
Point = (x, y)

Frame:
    pixels: bytes | SurfaceRef
    size_px: (w, h)
    scale: float            # point→pixel，本机=3.0，动态读取
    ts: float
    source_id: str

AXNode:
    role: str               # button/text/image/other...
    label: str              # 已清洗（SF Symbol 解析后）
    raw_label: str          # 原始（含私有区字形）
    value: str
    frame_pt: Rect
    frame_px: Rect          # 统一到像素
    frame_norm: Rect        # 归一化 0–1000
    state: {enabled, selected, focused}
    activation_point_px: Point | None
    children: [AXNode]

Element:                    # 融合后的统一元素（上层只见这个）
    id: str
    source: "ax" | "vision" | "fused"
    role: str
    name: str               # 最佳语义名（AX label / OCR / grounder caption）
    bbox_px: Rect
    bbox_norm: Rect
    tap_point_px: Point      # 已解析的真实落点（激活点/hit-test 校验/视觉中心）
    confidence: float
    fingerprint: Fingerprint
    ax_ref: AXNode | None
    visual_patch_hash: str | None

WorldState:
    frame: Frame
    ax_tree: AXTree | None
    elements: [Element]      # 去重、融合
    phash: str
    coord_space: {scale, size_px}
    ts: float

Action:
    verb: "tap"|"double_tap"|"long_press"|"swipe"|"scroll"|"type"|"wait"|"back"
    target_desc: str         # planner 给的自然语言元素描述
    target_ref: Element | None
    args: dict               # {text?, direction?, distance?, duration?...}
    expected_postcondition: Postcondition

Postcondition:
    kind: "text_appears"|"text_disappears"|"element_appears"|"screen_changed"|"region_changed"
    spec: dict

LocateResult:
    tap_point_px: Point
    bbox_px: Rect
    confidence: float
    source: "ax_frame"|"ax_activation"|"hit_test"|"vision"|"fused"
    candidates: [LocateCandidate]   # best-of-N / 调试用

Fingerprint:                 # 自愈定位用
    role: str
    name: str
    rel_position: (fx, fy)   # 归一化相对位置
    neighbor_labels: [str]
    visual_patch_hash: str

Flow:
    id, name, version: str
    steps: [FlowStep]
    metadata: {created_by: "agent"|"human", app, created_at}

FlowStep:
    verb: str
    target_desc: str
    target_fingerprint: Fingerprint
    args: dict
    expected_postcondition: Postcondition
    on_failure: "replan"|"retry"|"abort"
```

### 6.2 接口

```python
class DeviceBackend(Protocol):
    async def start(self) -> None
    async def stop(self) -> None
    async def capture(self) -> Frame
    def stream(self) -> AsyncIterator[Frame]
    async def read_ax(self, *, depth_cap=50, skip_invisible=True,
                      diff_from: AXTree|None=None) -> AXTree
    async def hit_test(self, point_px: Point) -> AXNode | None   # describe-point
    async def inject(self, gesture: Gesture) -> Ack
    def capabilities(self) -> Capabilities  # has_hit_test/stream/activation_point...

class Perception(Protocol):
    async def observe(self, *, want_ax=True, reuse_cache=True) -> WorldState
    def fuse(self, frame, ax_tree, ocr, detections) -> [Element]

class Locator(Protocol):
    async def locate(self, target_desc: str, ws: WorldState,
                     policy="rn_default") -> LocateResult

class Planner(Protocol):                # 云 Claude 实现 / 本地实现可替换
    async def next(self, goal, ws: WorldState, history) -> Action
    async def compile_flow(self, goal, ws: WorldState) -> Flow   # 预编译整条 flow

class Verifier(Protocol):
    async def confirm(self, action: Action, before: WorldState,
                      after: WorldState) -> Verdict   # {landed, evidence}

class Orchestrator(Protocol):
    async def run_goal(self, goal, mode="agentic") -> RunResult

class FlowRunner(Protocol):
    async def run(self, flow: Flow) -> RunResult        # 快路，漂移才回 planner

class FlowRecorder(Protocol):
    def record(self, run: RunResult) -> Flow

class GrounderService(Protocol):
    async def locate(self, image: Frame, desc: str, n=4) -> [LocateCandidate]
```

---

## 7. 阶段详解（6 段循环）

### 7.1 OBSERVE
- **双通道并行**：`capture()`（截图/流，目标 <100ms）∥ `read_ax(depth_cap≤62, skip_invisible=True)`（目标 <300ms）。
- 截图优先走持久流（IOSurface/H.264），逐帧 screenshot 仅作回退。
- AX 走 AXPTranslator 桥；支持 `diff_from` 只取变化节点。

### 7.2 UNDERSTAND（StateBuilder）
- **融合规则**：以 AX 节点精确 frame 为骨架；视觉补三类盲区——① SF Symbol 乱码 label → 图标检测/OCR/grounder 给语义名；② AX 不可见区（canvas/游戏）→ 纯视觉元素；③ **去重**（容器+label 双层合并为一个 Element）。
- **坐标统一**（头号静默失败点）：每个 Element 同时维护 `bbox_px / bbox_norm(0–1000)`；point→pixel 用动态 scale。
- **永远在线的廉价文本层**：Apple Vision OCR（13ms）每帧跑，供文本锚点与去乱码。
- **缓存/diff**：pHash/SSIM 比上帧，未变区复用解析。

### 7.3 PLAN（云）
- 输入 = 目标 + WorldState（**优先喂 AX 语义文本，省 ~10× token**，必要时附截图/SoM）+ 历史摘要（Notetaker）。
- 输出结构化 `Action`，含 `expected_postcondition`。
- **稀疏调用**：确定性规则能解决（目标已可见→直接 locate）就不调云。
- **预编译**：`compile_flow()` 一次性产出整条 `Flow`，交给 FlowRunner 快路执行。

### 7.4 LOCATE（RN-first 策略，无 testID）
策略 = **「最便宜的可靠路径优先」**，按元素逐个判定（非固定优先级）：
```
① AX 唯一、未合并、高置信匹配 → 直接用 AX frame 中心/激活点（最快, <50ms）
② 否则（合并大框 / 歧义 / 图标 / canvas / 低置信）→ 视觉 grounder ⊕ hit-test 仲裁  ← RN 主力
     - grounder: 截图+desc → 候选点 (best-of-N + verifier 重排)
     - hit_test(候选点): 问 OS「这点真实命中哪个元素」，与 desc 比对仲裁
③ 合并大框 → 当 ROI: 区域内用 视觉+OCR锚点+hit-test 扫描重建子目标
④ 自愈指纹: 跨帧/跨动作重定位
⑤ 仍低置信 → 升级回 planner（附候选）
```
- 落点选择：hit-test 校验点 > 激活点 > 视觉中心 > frame 几何中心。
- RN 现实：因合并/歧义普遍，多数交互元素会落到 ②，故视觉⊕hit-test 是 RN 主力；AX 直命中是「能省则省」的快路，不是默认。

### 7.5 ACT
- Indigo HID 直注，绕过 XCTest 慢路与坐标盲点。手势：tap/double/long-press/swipe/scroll/type。
- type 走 HID 键盘事件（回退 `simctl` 输入）。
- 注入打精确时间戳，供 VERIFY 与延迟核算。

### 7.6 VERIFY（取代固定 sleep）
- 三信号：① `expected_postcondition`（文本出现/导航等）；② 轻量 idle（连续 N 帧 pHash 稳定）；③ 有界区域 diff（动作区域是否变化）。
- 失败 → 在 ROI 内换点重试 → 仍失败升级回 planner（self-heal）。

---

## 8. Flow 层

- **两种执行模式**：
  - *Agentic*：每步可能调 planner，~600ms/步，用于首次/未知任务。
  - *Flow 重放*：planner 不在环，`LOCATE→ACT→VERIFY` 串跑，~150–250ms/步；可流水线（验证第 N 步时并行定位第 N+1 步）。
- **预编译**：planner `compile_flow()` → FlowRunner 快路连续执行，**仅在 VERIFY 失败/UI 漂移时回调 planner 修正**。
- **抗脆**：步骤引用元素用 `target_desc + Fingerprint`，**不存死坐标**；重放时重新 LOCATE，自适应布局/机型变化。
- **来源**：FlowRecorder 把成功的 agentic run 固化成 Flow；或人手写 JSON。

---

## 9. 设备后端

### 9.1 SimulatorBackend（M1/M2）— 三通道 + 回退矩阵
| 通道 | 主路径 | 回退 |
|---|---|---|
| Capture | 持久 IOSurface 零拷贝 → VideoToolbox H.264 流 | `simctl io recordVideo --codec=h264` 管道 / 逐帧 stdout |
| AXReader | `SimDevice.sendAccessibilityRequestAsync` → AXPTranslator 桥 | 自建调优 XCTest runner（限深/禁 visible/禁 quiescence） |
| HitTest | `idb ui describe-point` | 自建 XCTest hit-test / 基于 AX frame 的几何近似 |
| Injector | Indigo HID（iOS 26 = 9 参 digitizer 0x32） | idb_companion 注入 / 调优 XCTest tap |

### 9.2 RemoteDeviceBackend（M3）— 真机一等公民
- 通道全经 iOS 17+ **RemoteXPC over QUIC 隧道**（`tunneld`，pymobiledevice3，免越狱）。
- AX/注入/截图经设备内**常驻调优 XCTest helper**（= SimulatorBackend AX 回退方案的同一套工程，复用）。
- 单步延迟高于模拟器，AX 读取仍是瓶颈，由 on-device helper 增量 diff 优化。

---

## 10. Grounder 选型与部署
- **主力**：UI-Venus-1.5-30B-A3B（MoE，30B 总 / 3B 激活，Apache-2.0，ScreenSpot-Pro 69.6）。MoE 激活小 → M3 Max 48GB 上又快又准（4-bit ≈ 15GB）。
- **低延迟备胎**：UI-Venus-8B dense（Pro 68.4）/ Holo1.5-7B（acc/param 最佳）—— Flow 快路追求极致延迟时切换。
- **部署**：MLX-VLM 常驻服务；best-of-N 采样 + verifier 重排（指针式自带）；prefill 缓存。
- **选型在 M1 用 TitanLog 真实界面（含中文、图标、嵌套）实测确认 + MLX 转换/量化**。
- 评测只看 ScreenSpot-Pro（v2 已饱和）。

---

## 11. 延迟预算（M1 硬指标）
| 阶段 | Maestro 现状 | 目标 | 手段 |
|---|---|---|---|
| 观测·结构 | ~4000ms | <300ms | AXPTranslator/调优快照 |
| 观测·截图 | 170ms | <100ms | 持久流 |
| 定位 | — | <50ms(AX) / <800ms(视觉) | frame 直出 / 本地 grounder |
| 操作 | 含等待 | <30ms | HID 直注 |
| 验证 | 固定 sleep | <150ms | pHash 稳定检测 |
| **单步(AX 命中)** | ~4–6s | **<600ms** | ≥7× |
| **Flow 重放/步** | — | **~150–250ms** | 无 planner + 流水线 |

> **关于 planner 延迟（重要）**：上表是 **harness 机械开销**，**不含**云 planner 的 LLM 往返（~1–5s）。调研结论：传统每步延迟 75–94% 在 LLM 本身。因此 agentic 真实单步 = harness 开销 + planner 延迟（秒级）。我们对"快"的策略是**让 planner 稀疏/预编译**——把多步规划一次性做完、进 Flow 快路（planner 不在环），高频步骤只付机械开销——**而非寄望加速单次 LLM 调用**。这正是 Flow 层的核心价值，也是用户「规划好就直接快跑」诉求的落地。

---

## 12. 鲁棒性机制
- **自愈定位**：多属性 Fingerprint（role+name+相对位置+视觉 patch hash）跨帧重定位。
- **动作落地多信号判定**：后置条件 + idle + 区域 diff，禁用固定 sleep。
- **坐标统一**：px/norm 双坐标 + 动态 scale，根除 0–1000 归一化错配。
- **缓存/diff/重叠**：pHash/SSIM 预过滤；planner 思考时预取下一帧；推测 fork 留待后续（1.5–1.9×）。

---

## 13. 度量与评测
- **无标准 iOS grounding benchmark → 自建标注集**（基于 TitanLog + 若干 RN/原生 app）。
- grounding 精度：预测中心落入 GT bbox（**bbox/区域意图匹配，禁 exact-point**）。
- **动作落地率**（核心准度指标）：tap 后 `expected_postcondition` 满足的比例（对照 Maestro）。
- 端到端任务成功：基于状态/后置条件；报 mean±CI 多种子。
- steps/task 单列；图标/小目标用 best-of-N + judge。
- 单步延迟分解（capture/ax/locate/act/verify 各项）。

---

## 14. 里程碑与验收

### M1 — 单步延迟基准 + 风险消除 + grounder 选型（RN 化）
- 在 TitanLog 上选**嵌套/合并可点按钮**作为核心案例。
- **验收**：
  1. 产出延迟预算表全部真实数字，单步(AX 命中) < 600ms，对照 Maestro ≥7×。
  2. 四种定位法（AX 中心 / 激活点 / hit-test / 视觉）在真实 RN 界面上的**命中率对比表**。
  3. 4 个高风险通道逐一判定（成立/走回退），见风险矩阵。
  4. grounder 三候选实测，定主力 + MLX 部署跑通。

### M2 — 模拟器全 6 段循环 + Flow
- **验收**：agentic 模式跑通 TitanLog 上 ≥3 条真实多步任务；FlowRecorder 固化 + FlowRunner 重放，重放单步 ~150–250ms；漂移自愈生效。

### M3 — 真机后端
- **验收**：RemoteDeviceBackend 实现同接口，真机跑通 M2 同任务；复用 on-device helper 工程。

---

## 15. 风险与回退矩阵
| 风险 | 影响 | 回退 | 验证点 |
|---|---|---|---|
| AXPTranslator 桥不可用/不全/不够快 | AX 主路径失效 | 自建调优 XCTest runner | M1 |
| iOS 26 Indigo 9-参 HID 失效/崩 backboardd | 注入失效 | idb_companion / 调优 XCTest tap | M1 |
| 模拟器外部无法零拷贝读 IOSurface | 截图主路径失效 | recordVideo H.264 管道 | M1 |
| describe-point 在 RN 合并元素上不准 | hit-test 仲裁弱 | 视觉+VERIFY 重试为主 | M1 |
| grounder 在中文/图标 iOS UI 精度不足 | 定位准度 | 换候选 / best-of-N↑ / 微调 | M1 |
| RN gesture-handler 致 hit-test ≠ 真实 handler | 误点 | VERIFY 终裁 + ROI 换点 | M1/M2 |
| 真机 AX 读取太慢 | 真机延迟 | on-device 增量 diff + 限深 | M3 |

---

## 16. 技术选型清单
- 内核语言：Python 3.12（miniconda 已装）。
- 本地推理：MLX / mlx-vlm（M3 Max 48GB）。
- 模拟器底层：CoreSimulator / SimulatorKit（IOSurface/Indigo/AXPTranslator）、idb_companion（describe-point/注入回退）、`simctl`（recordVideo 回退）。
- 真机：pymobiledevice3（RemoteXPC/tunneld）、XCTest on-device helper（Xcode 26）。
- 视觉：Apple Vision framework（OCR 13ms）、YOLO 图标检测（MLX，可选）。
- 接口壳：MCP（与现有 Maestro MCP 同形态）。
- 参考代码：mobile-mcp（架构借鉴）、Mobile-Agent-v3（四角色上层参考）。

---

## 17. 开放问题
- AXPTranslator 桥的完整度（是否覆盖 RN 合并后被隐藏的子节点？）— M1 实测。
- describe-point 是否预测 RN gesture-handler 的真实 onPress — M1 实测。
- grounder 主力（30B-A3B）单次延迟是否拖累 agentic 单步 <600ms 目标，或需 8B 主力 — M1 实测定夺。
- Flow 数据结构是否需要支持分支/循环/条件（本期先线性，按需扩展）。
- 真机 H.264 截屏流的实际延迟档位 — M3。

---

## 18. 参考
- 一手实测：`docs/research/empirical-baseline.md`
- 调研综述（已对抗验证）：`docs/research/synthesis.md`
