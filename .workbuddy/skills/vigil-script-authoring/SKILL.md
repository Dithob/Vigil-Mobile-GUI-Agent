---
name: vigil-script-authoring
description: 把结构化测试用例写成可在 Android 真机执行的 uiautomator2 + pytest 自动化脚本。当用户需要为某个用例编写/修正自动化脚本、需要从零生成 case 脚本、需要为控件推理出稳定的定位符、需要在探索失败时改用手动录制兜底时使用。触发关键词：写用例脚本、生成自动化脚本、写 case.py、uiautomator2、控件定位、定位不到、元素找不到、手动录制、录制用例。不适用于：已有脚本的失败调试与修复（用 vigil-script-debugging）、从需求生成用例（用 vigil-case-generation）。
---

# vigil-script-authoring — 用例 → 可执行脚本

> **目标**：一次完整执行通过（`run_case --runs 1`）+ 执行时间受控（单 case ≤ 180s，单步 ≤ 70s）。
> 多轮稳定性验证由用户按需自行发起，不作为本 skill 的必选步骤。

> **本 skill 只管脚本的形态与稳定性**，不产出业务结论。用例的「意图」由上游 `vigil-case-generation` 决定，本 skill 无权修改。

---

## 一、九条铁律

分组：**四条铁律 + 两条质检律 + 两条时效律 + 一条探索止损律**。违反任意一条视为本次生成失败。

| # | 铁律 | 说明 |
| --- | --- | --- |
| ① | **必须连调试设备** | Phase 1 必须先建立设备会话（MCP `vigil-device-bridge` 的 `connect`）；连不上就停止，不要凭空写脚本 |
| ② | **准备阶段只准备，不写步骤代码** | Phase 1 产物只有脚本骨架 + `ui-index-predict.json`；步骤代码一律留到 Phase 2 写 |
| ③ | **单步调试与完整执行分工** | 单步验证走 `vigil-device-bridge` 的单步工具；完整执行统一走 `run_case.py --runs 1`。禁止用完整执行代替单步调试 |
| ④ | **一次完整执行通过即完成** | Phase 3 跑 `run_case.py --runs 1`，一次通过即收尾。不许为了「更稳」无限重跑 |
| ⑤ | **original_scenario 不可修改** ⭐ | Phase 1 锁定 Given/When/Then，全程不得为「跑通」而替换操作路径或弱化断言。由 Phase 2 末尾的 `case_audit` 统一检出偏离 |
| ⑥ | **知识沉淀强制执行** | 执行通过后，必须按 §5 沉淀评估清单逐项判断并执行；不允许跳过 |
| ⑦ | **单次生成 ≤ 30 分钟** | 从 Phase 1 开始计时；超时主动中断并请求人工协助。**禁止以「跑通」为唯一目标的无限循环探索** |
| ⑧ | **高级手势 2 次止损** | 双指缩放/三指/多点触控等场景，若在 L1~L4 各层均找不到稳定实现，**必须在 2 次尝试内停止并请求人工介入** |
| ⑨ | **探索无果必须转人工录制** | 当单步重试 ≥ 3 次、全局探索 ≥ 20 轮、Pre-Step 感知 ≥ 8 次仍无果时，**必须**调起手动录制流程（见 `references/manual-recording.md`），禁止继续猜测步骤 |

> **单轮闭环**：默认在一次响应内连续完成 Phase 1 → Phase 2 → Phase 3，中间不等用户确认。
> 只有遇到真实阻塞（设备不可用、需求缺口）才允许中断，并明确标注阻塞点。

> ⚠️ **措辞纪律**：铁律⑦⑧⑨ 里的阈值（30min / 2 次 / ≥3 / ≥20 / ≥8）是**熔断线**，不是质量指标。不要对外表述成「稳定性达标线」。

---

## 二、平台路由

skill 启动后先识别目标平台，再路由到对应工作流。

| 模式 | 触发条件 | 目标文件 | 设备类型 |
| --- | --- | --- | --- |
| **A: Android 用例**（默认） | 引用 `case.py` / 指定 Android 设备 / 未提及平台 | `case.py` | Android (adb) |
| **B: iOS 用例** | 提及 iOS / iPhone / `case_ios.py` / UDID / appium | `case_ios.py` | iOS (appium) |
| **C: 跨平台迁移** | 「基于 Android 写 iOS」「仿写 iOS 版本」「跨平台迁移」 | 目标平台文件 | 目标平台设备 |
| **D: 清单驱动走查** | 「走查」「数据走查」「批量走查」+ 提供清单文件；验证目标是数据/状态呈现而非交互流程 | 走查薄 case + 共享引擎 | Android (adb) |

**识别关键词**
- iOS：`iOS` / `iPhone` / `case_ios` / `appium` / `UDID` / `苹果`
- Android：`Android` / `安卓` / `case.py` / `adb` / `serial` / 默认
- 迁移：`迁移` / `仿写` / `基于…写…` / `转换` / `对应版本`
- 走查：`走查` / `数据走查` / `清单` / `营业状态` / `marker 是否正常`

**决策树**

```
用户请求
  ├─ 提及走查 / 清单文件 / 数据是否正常 → 模式 D（先读 references/walkthrough-guide.md）
  │   └─ 目标是交互流程/业务功能 → 不是走查，转模式 A/B
  ├─ 提及 iOS / iPhone / case_ios → 模式 B
  ├─ 提及「迁移/仿写/基于…写…」 → 模式 C
  └─ 其他 → 模式 A（默认）
```

> iOS 模式当前为**设计态**（`configs/device.yaml` 只有 Android 配置）。Vigil 的 iOS 适配层尚未实现，触发模式 B 时应明确告知用户「iOS 驱动未接入」，而不是硬编 iOS 脚本。

---

## 三、三阶段工作流

```
┌── Phase 1（准备）────────────────────────────────────────────────┐
│  拆需求 → 锁定 original_scenario（Given/When/Then 不可修改）      │
│  → 数据注入（需要精确坐标/ID 时走 vigil-ui-inspector 查询）        │
│  → 定位符静态推理（ui-index-predict.json）                        │
│  → 检索历史操作片段（vigil-knowledge-curation）                    │
│  → 生成骨架 → 起设备会话 → 启动被测 App                            │
└──────────────────────────┬──────────────────────────────────────┘
                           ↓
┌── Phase 2（探索-写-验证循环）────────────────────────────────────┐
│  ① Pre-Step【必须，禁止跳过】：关键路径全链路探索                  │
│     逐页控件快照感知 → 验证 Given/When/Then 关键控件可达性          │
│     关键路径确认 Gate（页面链 / When / Then / Pitfall 四项全通过）  │
│                                                                 │
│  ② 逐步探针编写 + 单步调试（Gate 通过后方可开始）                   │
│  for step i:                                                    │
│    决策   基于 Pre-Step 感知产物：locator / action / assertion     │
│    检索   写任何 helper 前先查已有公共方法（两步检索，见铁律⑥）      │
│    写     探针函数 _stepN_xxx + helper + summary                 │
│    执行   单步验证                                                 │
│    失败 → 按排查树定位 → 修正 → 重执行；通过 → step i+1            │
│    ⚠️ 预算耗尽 → 铁律⑦⑧⑨ 熔断，转人工                            │
│                                                                 │
│  ③ 全跑完整执行（所有探针单步通过后）                              │
│    run_case.py <case_path> --runs 1 --driver adb                │
│    失败 → 定位失败步 → 单步修正 → 重新全跑                         │
│                                                                 │
│  [全跑通过后] → case_audit 九维度自审（见 §4）                     │
└──────────────────────────┬──────────────────────────────────────┘
                           ↓
┌── Phase 3（收尾）─────────────────────────────────────────────┐
│  ① Lint 检查（按目录类型自动选规则集）                            │
│  ② run_case --runs 1 --driver adb --device-id <id>            │
│  ③ [必须] 执行知识沉淀（§5）                                     │
│  ④ [必须] 回写用例平台（若已接入，见 vigil-platform-adapter）      │
│  ⑤ 结果汇总 + 释放设备会话                                        │
└────────────────────────────────────────────────────────────────┘
```

> **case_audit 触发时机**：Phase 2 全部探针写完、lint 通过、全跑预演通过之后，`run_case` 之前**强制执行一次**（主 Agent 内联，无需 subagent），完成九维度自审（A–I），输出 `assertion_coverage_score` + `stability_score`。
>
> ⚠️ `assertion_coverage_score` / `stability_score` 是**自审用的内部信号**，不是对外承诺的指标。Vigil 当前不对外发布这两个分数的阈值口径。

---

## 四、case_audit 九维度自审

全跑通过后逐项自查，任一项不通过则回到 Phase 2 修正。

| 维度 | 检查内容 |
| --- | --- |
| **A 意图** | 脚本实现是否与 `original_scenario` 的 Given/When/Then 一致 |
| **B 断言** | 断言三件套是否齐备：screen（页面级）/ element（控件级）/ label（文案级） |
| **C 证据链** | 每一步失败时能否定位到具体元素与截图 |
| **D Then 映射** | 每个 Then 是否都有对应的显式断言，没有隐性通过 |
| **E 读图** | OCR / 视觉判定的使用是否克制（能靠控件树就不读图） |
| **F 验证点** | 一条用例的验证点是否被完整覆盖，有无被跳过 |
| **G L3 封装** | 坐标/模板匹配类兜底是否被封装成可复用 helper，而非散落内联 |
| **H 定位策略风险** | 是否存在脆弱的 xpath、是否退化了定位优先级 |
| **I 依赖与错误处理** | 环境依赖（登录态/GPS/配置）是否显式声明；异常是否有降级路径 |

---

## 五、知识沉淀（强制执行）

执行通过后按清单逐项判断：

1. **新增的公共方法** → 是否有复用价值？有则按 `vigil-knowledge-curation` 的准入门槛沉淀
2. **踩过的坑** → 是否有普适性？有则写入 `knowledge/incidents/`
3. **发现的页面模式** → 是否可抽象为页面对象？是则写入 `knowledge/patterns/`
4. **用例本身** → 质量达标的写入 `knowledge/cases/` 作为 Few-shot 素材
5. **不沉淀的** → 明确说明为什么（一次性、业务专属、证据不足）

> 沉淀去向的判据见 `vigil-knowledge-curation`。**沉淀是本体系「越用越准」的唯一回路，不许跳过。**

---

## 六、硬规则（lint 自动检查）

仅供参考，具体规则实现见 `references/lint-rules.md`：

| 规则 | 内容 |
| --- | --- |
| L-001 | 禁止硬编码坐标，除非确实无控件可定位（Canvas / 游戏画面）且已加注释说明 |
| L-002 | 显式等待必须取自 `configs/device.yaml → timeouts`，禁止凭感觉写 `sleep(3)` |
| L-003 | 定位优先级：`resourceId > text > contentDesc > xpath`（见 `configs/device.yaml → driver.locator_priority`） |
| L-004 | 每个用例函数必须可单独执行，不依赖执行顺序 |
| L-005 | 失败必须自动截图 + dump 控件树到 `outputs/reports/` |
| L-006 | `CASE_META.original_scenario` 必须存在且与上游用例一致 |

---

## 七、references 索引

| 文档 | 内容 | 何时读 |
| --- | --- | --- |
| `references/preparation-guide.md` | Phase 1 完整流程：拆需求、数据注入、骨架生成 | Phase 1 |
| `references/locator-inference.md` | 定位符静态推理，产出 `ui-index-predict.json` | Phase 1 第 3 步 |
| `references/authoring-guide.md` | Phase 2 探索-写-验证循环详解 | Phase 2 |
| `references/exploration-stop-loss.md` | 探索预算与熔断规则（铁律⑦⑧⑨ 展开） | Phase 2 卡住时 |
| `references/test-case-quality-principles.md` | 用例质量原则 | Phase 2 |
| `references/perception-strategy.md` | 感知策略：控件树 / OCR / 视觉的取舍 | Phase 2 需要感知时 |
| `references/ios-android-differences.md` | 双平台差异与迁移清单 | 模式 B/C |
| `references/manual-recording.md` | 手动录制兜底流程（铁律⑨） | 探索熔断时 |
| `references/walkthrough-guide.md` | 清单驱动走查流程（模式 D） | 模式 D |
| `references/lint-rules.md` | lint 规则全集 | Phase 3 |
| `references/known-problems.md` | 已知问题库 | 排查时 |
| `references/toolbox-api-guide.md` | 工具箱 API 速查 | 写脚本时 |

## 八、配套 skill / MCP

| 依赖 | 用途 | 边界 |
| --- | --- | --- |
| `vigil-script-debugging` | 脚本已存在、跑不通时的诊断修复 | 本 skill 只管从零生成与从零重写 |
| `vigil-knowledge-curation` | 查公共方法、沉淀经验 | 本 skill 在写 helper 前必须先查 |
| `vigil-case-ingest` | 用例格式不规范时先做接入转换 | 本 skill 消费结构化用例，不做格式解析 |
| MCP `vigil-device-bridge` | 设备会话、启停 App、单步执行 | 唯一允许的设备操作通道 |
| MCP `vigil-ui-inspector` | 控件树、截图、定位候选采集 | 唯一允许的 UI 采集通道 |
| MCP `vigil-artifact-store` | 脚本落盘与归档 | 落盘前强制 lint |

> **架构铁律**：不得绕过 MCP 直连 adb，不得绕过 `vigil.llm` 直接调厂商 SDK。
