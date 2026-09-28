---
name: vigil-script-authoring
description: |
  被测应用手动操作录制 skill。引导用户在手机上手动操作应用，自动采集每一步的截图、OCR 识别结果、
  XML 页面结构 dump、可点击元素列表、推断的点击坐标，保存为结构化录制日志。
  录制结束后，基于录制数据生成可执行的 UI 自动化用例 case.py。
  触发词：「录制用例」「手动录制」「引导录制」「record test case」以及用户想通过手动演示来生成自动化用例时。
  不适用于：已有现成 xlsx 用例转换（应使用 vigil-case-ingest）、已有 case.py 的稳定性维护（应使用 vigil-script-authoring）。
---

# vigil-script-authoring

> **核心能力**：交互式引导用户在手机上手动操作 → 自动采集操作上下文 → 结构化存储 → 生成可执行 case.py

---

## 1. 前置依赖

本 skill 通过 **MCP vigil-device-bridge** 工具连接设备和采集数据。开始录制前确认 MCP 服务可用。

使用的 MCP 工具：

| 工具 | 用途 |
|------|------|
| `list_devices` | 列出可用 ADB 设备 |
| `session_start` / `session_stop` | 占用/释放设备 |
| `snap` | 截图 + compact view（OCR 阅读顺序行 + XML 可交互节点） |
| `screenshot_with_ocr_and_yolo` | 截图 + OCR + 图标检测（YOLO/OmniParser） |
| `screenshot_with_element` | 截图 + XML UI 元素列表（rid/text/desc/clickable/bbox） |

录制产物生成使用项目脚本：
```
scripts/record_session.py generate --from-recording <recording.json> --domain <domain> --feature <feature>
```

---

## 2. 工作流总览

```
Phase 0: 准备 ── 列设备 → 连设备 → 确认场景 → 创建录制目录
Phase 1: 录制循环 ── 引导操作 → 采集前后页面 → 分析 diff → 保存步骤
Phase 2: 生成用例 ── 汇总录制 → 生成 recording.json → generate case.py → 审阅修正
```

---

## 3. Phase 0 —— 准备

### 3.1 列举设备

调用 `list_devices`（MCP 工具，无需参数），获取当前可用的 ADB 设备列表。

若有多个设备，询问用户选择哪一个。若只有一个设备，自动选用。

### 3.2 占用设备并开启 Session

调用 `session_start`，参数 `kind: "adb"`, `device_id: "<选定的设备 serial>"`。

成功后记录 device_id，后续所有操作均使用此 device_id。

### 3.3 确认录制场景

向用户询问以下信息（给出合理默认值，用户可直接回车确认）：

1. **domain**（业务域）：从 `search / bus / driving / walking / cycling / poi / mapcanvas` 中选择，或自定义
   - 默认根据用户描述推断
2. **feature**（特性名）：snake_case 简短描述，如 `keyword_search`、`stop_query`
   - 默认根据用户描述推断
3. **标题**：给这个录制的用例起个名字，如「搜索关键词→结果展示」

确认后创建录制目录（在项目根目录）：

```
recordings/<domain>/<feature>/
```

### 3.4 拍摄初始页面

调用 `snap`（MCP），参数 `kind: "adb"`, `device_id: "<device_id>"`, `format: "json"`。

获取初始页面状态（OCR 文本、XML 可交互节点、截图路径）。保存为 Step 0（初始态）。

---

## 4. Phase 1 —— 录制循环

### 4.1 录制循环协议

每一步遵循以下流程：

```
┌─────────────────────────────────────────────┐
│  Step N 开始                                │
│  1. 提示用户：「请执行下一步操作，完成后告诉我」│
│  2. 用户确认操作完成（如输入「next」「done」等）│
│  3. 等待页面稳定（2-3 秒）                    │
│  4. 调用 snap 采集 after 页面                │
│  5. 对比 before/after 页面差异               │
│  6. 自动推断操作描述，请用户确认               │
│  7. 保存步骤数据到 step_NNN/                 │
│  8. before := after，step += 1              │
└─────────────────────────────────────────────┘
```

### 4.2 交互式引导

**引导语模板**（每步开始前向用户说）：

```
━━━ Step {N} ━━━
📱 请在手机上执行操作（点击、输入、滑动等）
   完成后回复 'next' 继续，或回复 'done' 结束录制
   可选：回复 'describe <描述>' 手动描述这步操作
```

**用户可能的回复及处理**：

| 用户输入 | 处理方式 |
|----------|----------|
| `next` / `下一步` / `继续` | 等待页面稳定 → snap → 分析 |
| `done` / `结束` / `完成` | 终止录制循环，进入 Phase 2 |
| `undo` / `撤销` | 回退到上一步的 before 状态 |
| `skip` / `跳过` | 跳过本次采集，before 不变 |
| `describe <操作描述>` | 记录用户手动描述，仍做 snap 采集 |

### 4.3 采集当前页面（每步执行）

调用 **两种** 方式采集，获取互补信息：

**A. snap（compact view）—— 快速概览**

```
mcp_call_tool(vigil-device-bridge, snap)
参数: kind="adb", device_id="<device_id>", format="json", settle_ms=1000
```

获取：截图路径、OCR 阅读顺序行、XML 可交互节点列表。

**B. screenshot_with_element —— XML UI 树详情**

```
mcp_call_tool(vigil-device-bridge, screenshot_with_element)
参数: kind="adb", device_id="<device_id>", format="json", package="com.tencent.map"
```

获取：XML UI 元素详情（resource_id、text、content-desc、clickable、bounds/center）。

### 4.4 分析页面差异

对比 before 和 after 的 snap 结果，计算 diff：

1. **页面是否变化**：对比 XML 结构是否相同（hash 对比）
2. **消失的可点击元素**：before 有、after 没有的 clickable 节点 → **被点击的目标**
3. **新增的 OCR 文本**：after 有、before 没有的文本 → **页面跳转后出现的内容**
4. **消失的 OCR 文本**：before 有、after 没有的文本 → **离开的页面**
5. **新增的 resource_id**：after 新出现的 rid → **进入的新页面/组件**

### 4.5 推断操作描述

基于 diff 自动生成操作描述，向用户确认：

```
🤖 自动推断: 点击「搜索框」→ 进入搜索页，出现「历史记录」「美食」
   确认吗？(y/n，或输入修正后的描述)
```

推断规则（优先级从高到低）：
1. 若消失的可点击元素 ≥1 → 推断为"点击{元素标签}"
2. 若新增 OCR 文本 ≥2 → 推断为"跳转到{新页面特征}"
3. 若页面无变化 → 标记为"（无明显变化，可能是滑动/长按等）"

### 4.6 保存步骤数据

每步保存以下文件到 `recordings/<domain>/<feature>/step_NNN/`：

```
step_001/
├── before_snap.json       # snap 原始输出（before）
├── after_snap.json        # snap 原始输出（after）
├── before_elements.json   # screenshot_with_element 输出（before）
├── after_elements.json    # screenshot_with_element 输出（after）
├── diff.json              # 差异分析结果
├── step_meta.json         # 步骤元数据
│   {
│     "step": 1,
│     "timestamp": "2026-06-25T21:30:00",
│     "user_action_description": "点击搜索框",
│     "inferred_action": {"type": "click", "target": "搜索框", "confidence": "high"},
│     "page_before": {"ocr_texts": [...], "clickable_count": 5},
│     "page_after": {"ocr_texts": [...], "clickable_count": 8},
│     "disappeared_elements": [...],
│     "new_elements": [...],
│     "inferred_coordinates": {"x": 540, "y": 120}
│   }
└── snapshots/
    ├── before.png         # before 截图（从 snap artifact 复制或引用）
    └── after.png          # after 截图
```

> 注：截图文件可能较大（MCP 直接返回 base64 或保存到固定路径）。snap/screenshot_with_element 工具会自动落盘到 `./log/_debug/`。step 数据中以相对路径引用。

---

## 5. Phase 2 —— 生成用例

### 5.1 汇总录制数据

录制结束后，生成 `recordings/<domain>/<feature>/recording.json`，格式：

```json
{
  "meta": {
    "device_id": "xxx",
    "recorded_at": "2026-06-25T21:30:00",
    "total_steps": 5,
    "domain": "search",
    "feature": "keyword_search"
  },
  "steps": [
    {
      "step": 1,
      "action_description": "点击搜索框",
      "action_type": "click",
      "before_state": { "page_features": [...], "clickable_elements": [...] },
      "after_state": { "page_features": [...], "new_ocr_texts": [...] },
      "page_diff": { "page_changed": true, "disappeared_clickable": {...} },
      "evidence_files": {
        "before_snap": "step_001/before_snap.json",
        "after_snap": "step_001/after_snap.json",
        "before_png": "step_001/snapshots/before.png",
        "after_png": "step_001/snapshots/after.png"
      }
    }
  ]
}
```

### 5.2 生成 case.py 骨架

调用项目脚本：

```bash
PYTHONPATH=. .venv/bin/python scripts/record_session.py generate \
  --from-recording recordings/<domain>/<feature>/recording.json \
  --domain <domain> \
  --feature <feature>
```

此脚本会：
1. 读取 recording.json
2. 分析每步的 before/after 差异
3. 推断每步的 locator（优先 L1 structural_locator，降级 L2 text_ocr_helper）
4. 生成完整的 case.py（含 CASE_META、LOCATOR_STRATEGY_SUMMARY、run()、探针函数）
5. 保存到 `recordings/<domain>/<feature>/output/case.py`

### 5.2b 生成/填充 case.md（⚠️ 强制，不可省略）

> **背景**：`record_session.py generate` 与手动直写 case.py 的方式都**只产出 case.py**，
> 不会自动生成 `case.md`。根据项目规范（`vigil-script-authoring` SKILL §case目录结构），
> `case.md` 是**必需产物**，必须与 case.py 的实际步骤保持一致，不能是空骨架。
> **AI 必须在写完/审阅完 case.py 之后，立即基于录制数据生成或更新 case.md，禁止跳过此步骤。**

**执行时机**：
- 若 case 目录尚不存在 case.md → 先用 `generate_case.py`（vigil-script-authoring 提供）
  生成骨架，再在骨架基础上填充；
- 若 case.md 已存在（骨架或旧版本）→ 直接用 `replace_in_file`/`write_to_file` 覆写为下方内容。

**case.md 内容来源与生成规则**：

| case.md 章节 | 数据来源 |
|---|---|
| 标题 / case_id / domain / author / tier / priority / created_at | 与 `CASE_META` 保持一致 |
| 场景描述 | 录制时用户确认的场景目标 + 原始 Given/When/Then |
| 前置条件 | 录制 Step 0 采集到的初始页面状态（如登录态、定位城市） |
| **步骤与期望表** | 逐条对应录制的每个 Step：「操作」= 该步用户确认的操作描述；「期望结果」= 该步 diff 分析出的新增锚点/文案/组件（即 case.py 中对应探针函数里的 `ctx.expect` 断言内容） |
| 页面跳转链 | 汇总所有 Step 的 `page_before`→`page_after` 页面名，去重拼接，如 `MainMapPage → SearchInputPage → SearchSugListPage` |
| 截图索引 | 引用各 Step 的 `snapshots/after.png`（或 `run_case.py` 执行后生成的 `logs/<run_id>/snapshots/`） |
| 备注 | 录制中发现的特殊行为（如输入法兼容性、页面渲染延迟、需要多次等待等） |

**生成后自检**（缺一不可）：
- [ ] case.md 步骤数 == case.py 中 `run()` 编排的探针函数数（一一对应，不遗漏、不多余）
- [ ] 每条「期望结果」都能在对应探针函数的 `ctx.expect(...)` 断言文案中找到对应描述
- [ ] 页面跳转链与 `CASE_META["pages"]` 一致
- [ ] 前置条件与 `CASE_META["preconditions"]` 一致
- [ ] 若 case.py 在调试过程中修改过流程（如新增/删除步骤），必须同步重新生成 case.md，不能遗留旧版本描述

### 5.3 审阅和修正

生成 case.py + case.md 后，进行以下审阅：

1. **检查 LOCATOR_STRATEGY_SUMMARY**：每步的定位策略是否合理
2. **检查 CASE_META**：domain、feature、priority、tags 是否正确
3. **检查探针函数**：每种操作类型是否有适当的 wait_until_stable + 断言
4. **补充断言**：录制自动生成的断言较粗糙，根据需要补充 ctx.expect_* 调用
5. **核对 case.md**：按 5.2b 自检清单逐项核对，确保与 case.py 完全同步

### 5.4 迁移到正式目录

审阅确认后，将 case.py **与 case.md** 一并迁移到正式用例目录（两者必须同时存在，不可只迁移 case.py）：

```bash
mkdir -p outputs/scripts/<domain>/<case_id>/
cp recordings/<domain>/<feature>/output/case.py outputs/scripts/<domain>/<case_id>/
cp recordings/<domain>/<feature>/output/case.md outputs/scripts/<domain>/<case_id>/
```

> 若录制过程中直接在正式目录下编写 case.py（如骨架已由 `generate_case.py` 预先创建），
> 则无需迁移，但仍须完成 5.2b 的 case.md 覆写，不能保留生成骨架时的占位文本
> （如「（填充步骤）」「（填充期望）」）。

---

## 6. 交互协议速查

### 6.1 用户输入指令

在录制循环中，随时可以发送以下指令：

| 指令 | 简写 | 作用 |
|------|------|------|
| `next` | `n` | 完成当前步骤，进入采集 |
| `done` | `d` | 结束录制，进入生成阶段 |
| `undo` | `u` | 撤销上一步 |
| `skip` | `s` | 跳过当前步骤（不采集） |
| `describe xxx` | `desc xxx` | 手动描述当前操作 |
| `status` | `st` | 查看已录制步骤摘要 |

### 6.2 AI 引导模板

```
━━━ Step 2/5 ━━━
📱 当前页面: 搜索首页（识别到「搜索框」「历史记录」）
👆 请在手机上执行下一步操作
   完成后回复 'next' 继续
```

---

## 7. 录制产物目录结构

录制完成后，完整的产物目录：

```
recordings/<domain>/<feature>/
├── recording.json           # 录制汇总（供 generate 使用）
├── README.md                # 录制概览
├── step_000/                # 初始页面
│   ├── initial_snap.json
│   └── snapshots/initial.png
├── step_001/
│   ├── before_snap.json
│   ├── after_snap.json
│   ├── before_elements.json
│   ├── after_elements.json
│   ├── diff.json
│   ├── step_meta.json
│   └── snapshots/
│       ├── before.png
│       └── after.png
├── step_002/ ...
├── step_NNN/ ...
└── output/
    └── case.py              # 生成的自动化用例
```

---

## 8. 常见场景适配

### 8.1 搜索场景录制

触发：用户说「录制搜索关键词的用例」
- 推断 domain = `search`，feature = `keyword_search`
- 引导序列：首页 → 点击搜索框 → 输入关键词 → 查看结果 → 点击结果 → 查看详情

### 8.2 公交 / 路线场景录制

触发：用户说「录制公交查询的用例」
- 推断 domain = `bus`，feature = `stop_query`（根据操作推断）
- 引导序列：首页 → 进入公交 → 搜索站点 → 查看线路

### 8.3 录制 + 直接生成全流程

触发：用户说「帮我录制并生成用例」
- 完整执行 Phase 0 → Phase 1 → Phase 2（**含 5.2b case.md 填充，不可省略**）
- 最终产物：可直接运行的 `case.py` + 与之同步的 `case.md` + 录制证据

---

## 9. 注意事项

1. **设备独占**：录制期间设备被 session 占用，录制结束后必须调用 `session_stop` 释放
2. **等待稳定**：每次 snap 前等待 1-3 秒让页面动画完成（可通过 snap 的 settle_ms 参数控制）
3. **页面变化检测**：若连续两步的 XML hash 相同，提示用户「页面未变化，确认操作是否已执行」
4. **操作类型识别**：目前主要识别「点击」操作。滑动、长按、输入文本等操作需要用户通过 `describe` 手动标注
5. **截图存储**：MCP 工具自动落盘截图到 `./log/_debug/`，step 目录通过软链或复制引用
6. **生成后审阅**：自动生成的 case.py 是骨架，locator 策略和断言可能需要手工微调
7. **case.md 强制同步**（⚠️ 高频遗漏点）：录制/调试过程中 case.py 的步骤经常会被反复修改
   （新增/删除探针、调整定位策略），**每次 case.py 的步骤结构发生变化后，必须同步重新
   生成/更新 case.md**（见 §5.2b），严禁将 case.md 遗留为 `generate_case.py` 产出的占位
   骨架（「（填充步骤）」「（填充期望）」）或与实际步骤不符的旧版本。用户报告"没有生成
   case.md"或"case.md 与用例不匹配"时，视为本 skill 未完整执行，应立即补齐。
