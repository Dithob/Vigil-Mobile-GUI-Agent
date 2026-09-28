# runtime-and-cli-capability-matrix.md

> **本文职责**：回答 **"现在有哪些能力可用，应该从哪里取？"**
>
> - 想知道 **Phase 1 下一步怎么调、按什么顺序做**：看 [exploratory-debugging.md](exploratory-debugging.md)；
> - 想知道 **脚本里能直接写哪些 API / CLI 里有哪些命令 / OCR 与模板怎么暴露**：看本文；
> - 想知道 **模板资产如何沉淀、验证、管理变体**：看 [template-asset-workflow.md](template-asset-workflow.md)。
>
> **Skill 强提醒**：
>
> 1. 写 `case.py`（`run(ctx)` / 私有 helper）时，**只允许**使用本文 §2~§6 列出的入口；任何不在此清单里的内部模块，先走 §7 的“主动举手协议”。
> 2. 调试 / Phase 1 EXPLORE 时，**优先**使用本文 §8 列出的 `debug_cli` 命令；它们与 `case.py` 运行时 **严格同栈**。
> 3. **OCR / 模板匹配是 L2/L3 能力**：脚本里通过 `screen.*` / `find.*` / `vigil_toolbox.ocr` 取用；调试时通过 `debug_cli.screenshot_with_ocr*` / `debug_cli.template` 取用，**禁止**自己实例化 OpenCV / RapidOCR backend。
> 4. 缺能力时按 **`case.py 私有 helper → scripts → debug_cli → vigil_toolbox → vigil_core`** 升级；先提案，用户确认后再改。

本文是 **能力清单总表**。当你已经知道“下一步要做什么”，但不确定“该调用哪一层 API / CLI”，回到这里查。

---

## 1. 先用这一节快速反查

| 我现在要做什么 | 首选入口 | 继续看 |
|---|---|---|
| 点击、输入、返回、开 schema | `ctx.*` | [§2](#2-casepy-runctx-可用的运行时门面ctx) |
| 定位一个最终要被点击的目标 | `find.*` | [§3](#3-find-链唯一的定位入口) |
| 处理多候选、过滤、排序、组合 OCR 结果 | `screen.*` + `vigil_toolbox.*` | [§4](#4-screen-直接可用的感知-api-l2l3-暴露给脚本的核心通道)、[§5](#5-vigil_toolbox业务无关工具脚本里高频复用) |
| 取 OCR 文本、重做局部 OCR | `screen.ocr_lines` / `vigil_toolbox.ocr` | [§4](#4-screen-直接可用的感知-api-l2l3-暴露给脚本的核心通道)、[§5.3](#53-ocr--文本规范化--局部识别) |
| 图标、浮层按钮、画布元素定位 | `find.template(name)` | [§3](#3-find-链唯一的定位入口) |
| 调试看当前屏幕、看 OCR/YOLO bbox | `debug_cli.snap` / `screenshot_with_ocr*` | [§8.2](#82-屏幕--感知explore) |
| 沉淀和验证模板资产 | `debug_cli.crop` / `debug_cli.template` | [§8.3](#83-l3-模板资产生命周期图标--画布按钮必看) |
| 执行 helper 或整段 `run(ctx)` | `debug_cli.exec_step` | [§8.4](#84-定位--helper-验证write--verify) |
| 多次执行稳定性验证 | `scripts/run_case.py` | [§9](#9-skill-scripts生成--静态检查--多次执行) |

---

## 2. case.py `run(ctx)` 可用的运行时门面：`ctx`

> 入口：`scripts/run_case.py` → `build_context(...)` → `case_module.run(ctx)`。
> **case.py 不允许自行构造 `Context`**；也不允许 `from outputs.vigil_core.runtime.context import Context`。

### 2.1 感知与等待

| API | 用途 | 备注 |
|---|---|---|
| `ctx.capture(stable=True, settle_ms=0) -> Screen` | 拿一次稳定截图 + XML + 缓存感知对象 | **统一感知入口**；脚本里的 OCR/模板从 `Screen` 取，不直接调 backend |
| `ctx.wait_until_stable(min_frames=3, diff_threshold=200, max_wait_seconds=5.0, interval_seconds=0.3) -> Screen` | 等页面静止 | 替代裸 `time.sleep` |

### 2.2 动作

| API | 用途 | 强制约束 |
|---|---|---|
| `ctx.tap(target, name=None, description="")` | 点击 `Locator / Element / ClickTarget / (x, y)` | 自动 before/after capture + step trace；不要绕到 `ctx.driver.tap(...)` |
| `ctx.long_press(target, duration_ms=800, name=None, description="")` | 长按 | 同上 |
| `ctx.swipe(x1, y1, x2, y2, duration_ms=300, name=None, description="")` | 滑动 | 默认记录 `L4 custom_script` 轨迹 |
| `ctx.input_text(text, name=None)` | 输入文字 | 通常接在聚焦输入框后 |
| `ctx.press_enter() / press_back() / press_home()` | 系统按键 | — |
| `ctx.open_schema(url, description="", restart_app=True, package=None)` | 直接通过 schema 拉起页面 | 比长 UI 路径更稳；**优先用 `schema_jump` 封装（见 SKILL.md §4.8.1.1）** |

### 2.3 断言

| API | 用途 |
|---|---|
| `ctx.expect(condition, message="")` | 通用布尔断言 |
| `ctx.expect_text_exists(pattern, in_xml=True, in_ocr=True)` | 屏幕上必须看到文本 |
| `ctx.expect_not_text_exists(pattern)` | 屏幕上必须看不到文本 |
| `ctx.expect_page_changed(baseline=None)` | 页面指纹变化断言 |

### 2.4 环境、证据、meta

| API | 用途 |
|---|---|
| `ctx.env.lock(city=..., language=..., theme=..., font_scale=...)` | 锁定环境 |
| `ctx.env.ensure_locked()` | 开头校验环境是否已锁 |
| `ctx.evidence.case_meta[...]` | 写运行时上下文/证据补充 |
| `ctx.recorder` | 由 runner 控制，case 内不要改 |

### 2.5 `ctx.driver` 的边界

只在 **ADB shell / 极底层设备行为** 场景透传，且必须在注释中说明意图与超时。**不要**用它替代 `ctx.tap` / `ctx.open_schema` 这类已有高层能力。

---

## 3. `find` 链：唯一的定位入口

> `from outputs.vigil_core import find`。
> 所有 L1~L3 定位都通过 `find` 产出 `Locator`，**禁止** case.py 直接构造 `Locator` 或 `_XmlSource/_TextSource/_TemplateSource`。

### 3.1 链式起始

| 入口 | 层级 | 说明 |
|---|---|---|
| `find.xml(rid=..., text=..., desc=..., clz=...)` | L1 | 结构化 UI 定位；文字/控件首选 |
| `find.text(pattern, in_xml=True, in_ocr=True)` | L2 | 先 XML text，再 OCR |
| `find.ocr(pattern)` | L2 | 强制只走 OCR |
| `find.template(name, threshold=0.6)` | L3 | 图标 / 画布按钮定位入口 |

### 3.2 链式扩展

```python
loc = (
    find.xml(rid="com.tencent.map:id/route_nav")
    .or_text(r"开始导航")
    .or_template("route_nav_icon")
    .in_region(layout.region_right_bottom(screen))
    .require_visible()
    .with_description("右下角开始导航按钮")
)
```

| 方法 | 作用 |
|---|---|
| `.or_xml(...)` / `.or_text(...)` / `.or_ocr(...)` / `.or_template(...)` | 增加兜底策略；顺序就是优先级 |
| `.in_region(bbox)` | 限定搜索区域 |
| `.require_visible()` | 过滤不可见节点 |
| `.with_description(text)` | 写入定位说明 |
| `.resolve(screen) -> Element \| None` | 手动求值；多候选 L4 helper 才常用 |

### 3.3 什么时候直接 `ctx.tap(locator)`，什么时候先 `.resolve(screen)`

| 场景 | 方式 |
|---|---|
| 只是定位一个目标并点击 | `ctx.tap(locator, ...)` |
| 需要检查命中了哪层策略、或继续加工 `Element` | `elem = locator.resolve(screen)` |
| 需要对多候选自己筛选 | `screen.find_*` / `screen.ocr_lines` 后自行构造 `Element` |

---

## 4. `Screen` 直接可用的感知 API（L2/L3 暴露给脚本的核心通道）

`screen = ctx.capture()` 拿到的 `Screen` 带懒加载缓存，是脚本里 **OCR / 模板 / XML 查询** 的统一入口。

| API | 类型 | 备注 |
|---|---|---|
| `screen.image_bytes / xml_text / width / height` | 基础属性 | `image_bytes` 可给 `vigil_toolbox.ocr.recognize_lines(...)` |
| `screen.xml_nodes -> list[XmlNode]` | UI 树节点 | 结构化查询基础 |
| `screen.ocr_lines -> list[OCRLine]` | 运行时 OCR | 首次访问才触发，带缓存 |
| `screen.templates(name, threshold=0.6) -> list[TemplateHit]` | 运行时模板匹配 | 自动遍历主模板与变体 |
| `screen.op_elements -> list[OPElement]` | YOLO/OmniParser 结果 | 主要用于探索/资产辅助，不直接作为点击策略 |
| `screen.fingerprint -> FingerPrint` | 页面指纹 | 用于页面变化比较 |
| `screen.find_xml(...) -> list[XmlNode]` | XML 查询 | 便于多选场景 |
| `screen.find_text(pattern, in_xml=True, in_ocr=True)` | 文本命中 | XML 优先，再 OCR |
| `screen.find_ocr_lines(pattern) -> list[OCRLine]` | OCR 全量命中 | 多候选筛选常用 |

### 4.1 `screen.*` 与 `find.*` 的分工

| 场景 | 优先入口 |
|---|---|
| 最终要交给 `ctx.tap` 的单个目标 | `find.*` |
| 要遍历多个候选、过滤广告、排序 | `screen.*` |
| 图标定位 | `find.template(name)` |
| 断言某段文本存在 | `ctx.expect_text_exists(...)` |

### 4.2 OCR / 模板的脚本暴露方式（强提醒）

- **OCR**：优先 `screen.ocr_lines`；对局部图、历史图重识别才用 `vigil_toolbox.ocr.recognize_lines(...)`；
- **模板**：优先 `find.template(name)` 或 `screen.templates(name)`；
- **禁止**：`import RapidOCR`、`import OpenCVTemplateBackend`、自己初始化 backend。

---

## 5. `vigil_toolbox`：业务无关工具（脚本里高频复用）

> `from outputs.vigil_toolbox import layout, click_target as ct, ocr, template, wait, assertions, canvas, perception`

### 5.1 `layout` — 几何 / 区域 / 卡片聚类

```python
layout.horizontal_overlap(a, b) -> int
layout.vertical_overlap(a, b) -> int
layout.is_left_of(a, b, threshold=0) -> bool
layout.is_below(a, b, threshold=0) -> bool
layout.sort_top_to_bottom(items)
layout.sort_left_to_right(items)
layout.ocr_lines_below(anchor_bbox, lines, max_distance=None) -> list[OCRLine]
layout.ocr_lines_right_of(anchor_bbox, lines, max_distance=None) -> list[OCRLine]
layout.merge_nearby_ocr_lines(lines, y_threshold=12, x_gap=24) -> list[OCRLine]
layout.expand_to_parent_card(target_bbox, screen, max_card_height=480) -> Element
layout.group_lines_to_cards(lines, vertical_gap=32) -> list[Element]
layout.region_top(screen, h_ratio=0.18) -> BBox
layout.region_right_bottom(screen, w_ratio=0.35, h_ratio=0.35) -> BBox
layout.region_bottom_sheet(screen, h_ratio=0.5) -> BBox
layout.detect_bottom_sheet_state(screen) -> "collapsed"|"half"|"full"|"unknown"
```

### 5.2 `click_target` — 从 bbox 变成更安全的点击点

```python
ct.build_click_target(element, prefer="center", offset_dp=None,
                      expand_to_parent_card=False) -> ClickTarget
ct.safe(element) -> ClickTarget
```

> **强提醒**：OCR / Template 命中的 bbox 不是最终点击坐标；点击前要经过 `Element.click_target(...)` 或 `ct.build_click_target(...)`。

### 5.3 `ocr` — 文本规范化与局部识别

```python
ocr.normalize_text(text) -> str
ocr.looks_like_distance(text) -> bool
ocr.looks_like_time(text) -> bool
ocr.looks_like_price(text) -> bool
ocr.sort_ocr_lines(lines) -> list[OCRLine]
ocr.recognize_lines(image_bytes, region=None) -> list[OCRLine]
ocr.recognized_text(image_bytes, region=None) -> str
```

使用原则：

- 日常场景优先 `screen.ocr_lines`；
- 只在 **局部 PNG / 历史截图** 场景使用 `ocr.recognize_lines(...)`；
- 不要在 case.py 中自己初始化 OCR backend。

### 5.4 `template` — 模板结果筛选

```python
template.best_hit(hits) -> TemplateHit | None
template.filter_in_region(hits, region) -> list[TemplateHit]
```

> 真正的模板匹配发生在 `screen.templates(name)`；本模块只做结果筛选与二次加工。

### 5.5 `wait` — 稳定等待

```python
wait.wait_until_text_appears(ctx, pattern, max_wait_seconds=10.0, interval_seconds=0.4) -> bool
wait.wait_until_text_disappears(ctx, pattern, max_wait_seconds=10.0, interval_seconds=0.4) -> bool
wait.wait_until_page_changed(ctx, baseline_screen, max_wait_seconds=5.0, interval_seconds=0.4) -> bool
```

### 5.6 `assertions` — 类型化文本断言

```python
assertions.assert_distance_like(text)
assertions.assert_time_like(text)
assertions.assert_price_like(text)
assertions.assert_eta_like(text)
```

### 5.7 `canvas` — 地图画布通用能力

```python
canvas.main_canvas_region(screen) -> BBox
canvas.find_marker(screen, template="poi_marker", region=None, near_text=None) -> Element | None
```

### 5.8 `perception` — OCR / Template / YOLO 结果融合与截图分析

```python
perception.detect_icon_buttons(region, use_op=True, use_template=True,
                               op_elements=..., template_hits=...) -> list[Element]
perception.choose_by_anchor(candidates, near_text=r"...",
                            near_lines=screen.ocr_lines, max_distance=200) -> Element | None
perception.screenshot_with_ocr(driver, ocr_backend=None, region=None,
                               stable=True, settle_ms=0) -> ScreenshotAnalysisResult
perception.screenshot_with_yolo(driver, yolo_backend=None, region=None,
                                stable=True, settle_ms=0) -> ScreenshotAnalysisResult
perception.screenshot_with_ocr_and_yolo(driver, ocr_backend=None, yolo_backend=None,
                                        region=None, parallel=True,
                                        stable=True, settle_ms=0) -> ScreenshotAnalysisResult
```

**多次调用时要复用 backend 实例**，避免重复加载模型。

---

## 6. `vigil_core` 直接 import 的最小集合

```python
from outputs.vigil_core import (
    find,
    screenshot_with_ocr,
    screenshot_with_yolo,
    screenshot_with_ocr_and_yolo,
)
from outputs.vigil_core.types import (
    BBox, Element, OCRLine, TemplateHit, XmlNode, ClickTarget, OPElement,
)
```

| 名称 | 谁用 |
|---|---|
| `find` | case.py 的定位入口 |
| `screenshot_with_*` | 运行时截图分析；探索场景更常用 CLI 包装 |
| `types.*` | L4 helper 构造标准对象时使用 |
| `Context` / `build_context` | **runner / CLI** 用，不直接出现在 case.py |

### 6.1 脚本侧禁止 import 清单

- `vigil_core.runtime.context.Context` 直接构造；
- `vigil_core.perception.ocr_backend.RapidOCRBackend` / `template_backend.OpenCVTemplateBackend` 直接构造；
- `vigil_core.device.factory.acquire_device`（除非你正在写 runner / debug_cli）。

---

## 7. 能力缺口的“主动举手”协议

发现现有 API 不能稳定满足时，按下表判断落点，**先提案，用户确认后再改**：

| 缺口性质 | 默认落点 | 何时升级 |
|---|---|---|
| 当前 case 专属的过滤 / 正则 / 排序 | `case.py` 私有 helper | 一般不升级 |
| 一次性诊断、索引、批量执行 | `.workbuddy/skills/.../scripts/` | 只服务 Skill 工作流 |
| 单步探索、模板验证、设备会话 | `outputs/tools/debug_cli/` | 要求与 case 同栈 |
| 5+ case 复用的通用能力 | `outputs/vigil_toolbox/` | 业务无关、命名清晰 |
| 底层设备 / 感知 / backend / 运行时上下文 | `outputs/vigil_core/` | 需要统一 trace/evidence |

### 7.1 MCP 工具参数缺失时的处理策略

> **原则：先补参数，后降级 CLI。** MCP 报 `--kind`/`--device-id` 缺失，**不代表 MCP 不可用**，通常只是调用方未传完整参数。

| 步骤 | 动作 | 说明 |
|------|------|------|
| **1. 读取 session** | 调用 `session_status()` MCP 工具 | 获取当前 `device_id` 与 `kind` |
| **2. 补全参数重试** | 以完整参数重新调用 MCP | `snap(kind="adb", device_id="<id>")` |
| **3. 降级 CLI（兜底）** | 仅当补全后 MCP 仍失败 | 使用 §8 CLI 命令，传入 `--kind adb --device-id <id>` |

**补全示例**：

```text
# 步骤 1：取 device_id
session_status()
# → 返回 {"device_id": "emulator-5554", "kind": "adb", ...}

# 步骤 2：带完整参数重试
snap(kind="adb", device_id="emulator-5554")
exec_step_with_observ(case_path="outputs/scripts/.../case.py",
                      call="_step_1",
                      kind="adb",
                      device_id="emulator-5554")
```

> **何时才真正降级 CLI**：补全参数后仍报错（如 MCP server 异常、进程崩溃），才切换 §8 等价 CLI 命令。  
> **禁止行为**：收到参数缺失报错后，不查询 session 直接降级 CLI——这会掩盖参数问题，导致 CLI 也因无 device_id 而失败。

---

## 8. `debug_cli` 命令矩阵（Phase 1 EXPLORE / VERIFY 主战场）

> **强提醒**：所有 CLI 子命令都基于 `_session.acquire_or_rebuild(require_existing=True)`，与 `run_case.py` 运行时 **同栈**；CLI 看到的就是 `case.py` 能看到的。
>
> 如果你想知道 **按什么顺序使用这些命令**，回 [exploratory-debugging.md](exploratory-debugging.md)。本节只负责告诉你 **有哪些命令、分别解决什么问题**。

### 8.1 会话生命周期

| 命令 | 作用 | 同栈等价 |
|---|---|---|
| `python -m outputs.tools.debug_cli.session start --kind adb [--device-id <serial>]` | 取设备并落 `./log/_debug/session.json` | `acquire_device(prefer=["adb"])` |
| `... .session status` | 查看当前 session | — |
| `... .session stop` | 释放 session | `driver.close()` + `clear_session` |

### 8.2 屏幕 / 感知（EXPLORE）

| 命令 | 作用 | 同栈等价 / 输出 |
|---|---|---|
| `... .snap [--no-ocr] [--debug] [--tag stepN] [--format json]` | 一次 capture + compact view | `screen = ctx.capture()`；落 `screen.png / ui.xml / view.json` |
| `... .screenshot_with_ocr [--region x1,y1,x2,y2]` | 截图 + OCR bbox | `screenshot_with_ocr(driver)` |
| `... .screenshot_with_yolo [...]` | 截图 + YOLO bbox | `screenshot_with_yolo(driver, ...)` |
| `... .screenshot_with_ocr_and_yolo [--sequential]` | 同帧 OCR + YOLO | `screenshot_with_ocr_and_yolo(driver, parallel=True)` |

使用提醒：

- OCR / YOLO bbox 主要用于探索和模板沉淀；
- 不直接拿这些 bbox 当运行时点击点；
- `--region` 在截图分析类命令上都值得优先用来缩小范围。

### 8.3 L3 模板资产生命周期（图标 / 画布按钮必看）

| 命令 | 作用 |
|---|---|
| `... .crop --name X --bbox x1,y1,x2,y2 [--dest global\|case-private\|custom] [--case <path>] [--dest-dir <path>] [--from-image <png>] [--tag 0.85x] [--note "..."]` | 从当前屏幕或历史图裁剪模板，生成 png + meta.json |
| `... .template --name X [--threshold 0.6] [--region x1,y1,x2,y2] [--from-image <png>] [--list-assets]` | 验证模板命中、查看 score/scale/bbox/annotated |

> `template` 的命中行为与 case.py 内的 `screen.templates(name)` / `find.template(name).resolve(screen)` 保持一致。

### 8.4 定位 + helper 验证（WRITE → VERIFY）

| 命令 | 作用 | 同栈等价 |
|---|---|---|
| `... .find --rid X --xml-text Y --or-text Z --or-template W --or-ocr ... --template-threshold 0.6 --require-visible [--show-view]` | 验证 `find.xxx().or_xxx().resolve(screen)` 的命中策略与 attempts | 对应 case 内 `find` 链 |
| `... .exec_step --case <case.py> --call _func [--no-ocr] [--settle-ms 600]` | 执行 case 内单个 helper | `case_module._func(ctx)` |
| `... .exec_step --case <case.py> --run` | 执行整段 `run(ctx)` | 近似 `run_case.py --runs 1` |

### 8.5 artifact 落地（统一根目录 `./log/_debug/`）

| 子目录 | 内容 |
|---|---|
| `session.json` | 当前调试设备描述 |
| `snap/<ts>/` | `screen.png`、`ui.xml`、`view.json`、可选调试图 |
| `screenshot_with_*/*/<ts>/` | `screen.png`、`analysis.json` |
| `crop/<ts>/` | 原始截图备份 |
| `template_<name>/<ts>/` | `result.json`、`annotated.png` |
| `find/<ts>/` | `result.json`、`screen.png`、`ui.xml` |
| `exec_step/<ts>/` | `evidence/`、`after.png`、`after.xml`、`after_view.json` |

---

## 9. SKILL `scripts/`（生成 / 静态检查 / 多次执行）

> 这些脚本服务于 Skill 工作流，不属于 case 运行时本体。

| 入口 | 用途 | 阶段 |
|---|---|---|
| `python .workbuddy/skills/vigil-script-authoring/scripts/generate_case.py` | 生成 `case.py` 骨架 | Phase 0 |
| `python .workbuddy/skills/vigil-script-authoring/scripts/case_index.py [search\|build]` | 解析 / 检索 `@operation` | Phase 0 / 2 |
| `python .workbuddy/skills/vigil-script-authoring/scripts/lint_case.py path/to/case.py` | 静态检查 | Phase 2 |
| `python .workbuddy/skills/vigil-script-authoring/scripts/run_case.py path/to/case.py --runs 10 [...]` | 多次执行与稳定性验证 | Phase 2 |

### 9.1 `run_case.py` 对 case 作者意味着什么

- `run_case.py` 会负责 `build_context(...)`，自动准备 `driver / env / evidence / recorder`；
- `case_module.run(ctx)` 里拿到的 `ctx`，天然就拥有本文 §2~§6 的能力；
- 因此：**能在 `debug_cli.exec_step --run` 跑通的 case，原则上就能直接交给 `run_case.py` 继续做多次执行。**

---

## 10. 自检表（写完 case 前过一遍）

- [ ] 动作用的是 `ctx.tap / long_press / swipe / input_text / press_* / open_schema`；
- [ ] 单目标定位用的是 `find.*`，没有手写 `Locator()`；
- [ ] 多候选处理走的是 `screen.*` / `vigil_toolbox.*`；
- [ ] OCR 走的是 `screen.ocr_lines` 或 `vigil_toolbox.ocr.recognize_lines(...)`；
- [ ] 模板走的是 `find.template(name)` / `screen.templates(name)`；
- [ ] 没有 `import RapidOCR` / `import OpenCVTemplateBackend`；
- [ ] 等待用的是 `ctx.wait_until_stable` 或 `vigil_toolbox.wait.*`；
- [ ] 点击 bbox 前做了 `ClickTarget` 处理；
- [ ] 已能在 `debug_cli.exec_step --run` 跑通；
- [ ] 准备进入 Phase 2 时，再交给 `run_case.py --runs N` 做稳定性验证。
