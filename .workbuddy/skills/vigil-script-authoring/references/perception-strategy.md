# perception-strategy.md

> 在被测应用复杂 UI 中如何选择 XML / OCR / 模板 / OmniParser / 坐标。

## 1. 优先级表

统一使用 `L1~L5` 策略编码，脚本日志、`locator_strategy_summary`、失败证据包都使用同一套层级。YOLO/OmniParser 不作为运行时 L 层级，只作为 L3 模板资产生成辅助：识别 bbox → 裁剪局部图片 → 保存模板 → 后续执行直接走 L3。

| 层级 | 策略编码 | 策略 | 适合场景 | 稳定性 | 执行时间 |
|---|---|---|---|---|---|
| L1 | `structural_locator` | Source Agent 空间定位 + `XPath / Accessibility / DOM / XML resource-id / content-desc` | 系统弹窗、原生按钮、输入框、tab、同源可推断组件 | 高 | 快 |
| L2 | `text_ocr_helper` | `XML text / OCR + helper` | 动态文本、POI 名、距离、榜单、线路名、ETA | 中高 | 中 |
| L3 | `template_visual` | 模板匹配 | 图标、地图画布按钮、固定视觉元素；模板可由 YOLO/OmniParser bbox 裁剪生成 | 中 | 中 |
| L3 | `vlm_visual` | **VLM 大模型视觉识别**（CodeBuddy CLI + hy4-preview） | **颜色/样式/渲染质量等视觉语义断言、纯图形元素（自车标/方向圈）、多图对比；L1/L2/模板均无法严格验证时的权威手段**（SKILL.md §4.4.C） | 中（判断有非确定性，需软断言聚合） | 慢（单次 10-60s） |
| L4 | `custom_script` | case 私有脚本策略：候选筛选、业务过滤、排序、多证据合成 | 需要业务规则判断的卡片、列表、组合操作 | 取决于实现 | 取决于实现 |
| L5 | `precise_xy_fallback` | 精准坐标 / 归一化坐标 | 兜底，仅 env lock 严格通过时使用 | 低 | 快 |

**默认顺序**：L1 → L2 → L3 → L4 → L5。同一元素至少给 2 种证据。每个关键动作必须在 `description` 和 `locator_strategy_summary` 中说明实际命中的 L 层级。

**重要补充**：`L1 / L2 / L3` 对不同场景各有优势，不存在绝对统一优先级；操作与断言都必须按目标类型选择：

| 目标类型 | 推荐顺序 | 说明 |
|---|---|---|
| 文字 / 组件 | `L1 direct id/accessibility/resource-id` → `L2 direct OCR/XML text` → `L1+L4 helper` → `L2+L4 helper` | 不适合 `L3`，不要把文字截图做模板；候选过多时再叠加 `L4` 做过滤/排序 |
| 图标 / 图形 | `L1` → `L3 template_visual` → `L3+L4 helper` → `L2` | 固定视觉优先模板；`L2` 仅作为附近文字锚点或兜底 |
| **视觉语义断言**（颜色/样式/渲染质量/纯图形/多图对比） | **`L3 vlm_visual`（唯一可行手段）** | OCR 文字断言在此场景是假验证；`vigil_toolbox.vlm.verify/verify_any/locate`，见 SKILL.md §4.4.C |

## 2. 各场景的推荐组合

| 元素类型 | 推荐 locator |
|---|---|
| 顶部搜索框 | L1：`find.xml(rid=...).or_text(r"^搜索").or_template("search_icon")` |
| 列表中的 POI 卡片 | L2+L4：`find.text(POI_KEY).or_ocr(POI_KEY)` 后 `expand_to_parent_card`，再由 case 私有规则筛选 |
| 地图右下角 "我的位置" 按钮 | L3：`find.template("my_location")`（图标稳定）|
| 路线方式 tab | L1/L2：`find.xml(text=r"驾车|公交")`，L3 兜底 `find.template("route_driving_icon")` |
| 抽屉 handle | L3：`find.template("bottom_sheet_handle")` + `prefer="handle_center"` |
| 地图 marker | L3：`find.template("poi_marker")` + `near_text` 锚点；缺模板时先用视觉模型辅助裁剪模板资产，后续仍走 L3 |

## 3. 地图画布（MapView / SurfaceView / GLSurfaceView）特殊规则

1. 一旦目标 bbox 落在画布区域内，**默认禁用 XML 主证据**；
2. 运行时优先 L3 模板 / OCR / 相对锚点；
3. 缺模板时，先用 `debug_cli.crop` 从当前屏幕 bbox 裁剪保存为模板资产，后续执行直接走 L3 模板匹配；如需大规模发现候选 bbox，可在模板资产生成阶段受限调用 YOLO/OmniParser/图像特征（≤ 2 次 / case），用其 bbox 输出做裁剪，**禁止运行时反复调用**；
4. 坐标只能作为最后兜底，必须记录依赖的分辨率、density、主题。

`vigil_toolbox.canvas.main_canvas_region(screen)` 返回画布范围，`canvas.find_marker(...)` 提供 "模板 + 锚点" 组合查询。

完整模板资产工作流（crop / template / 多尺度变体 / case.py 消费）见 [template-asset-workflow.md](template-asset-workflow.md)。

## 4. ClickTarget：bbox 中心点不到怎么办

OCR bbox 只覆盖文字，列表项点击热区不一定在中心。

```python
elem.click_target(prefer="center")             # 默认
elem.click_target(prefer="left_center")
elem.click_target(prefer="right_center")
elem.click_target(prefer="card_safe_area")
elem.click_target(prefer="row_left_center")
elem.click_target(prefer="handle_center")
elem.click_target(offset_dp=(24, 0))
elem.click_target(expand_to_parent_card=True)
```

**默认策略对照表**：

| 元素类型 | 默认点击策略 |
|---|---|
| XML button | `center` |
| OCR 短按钮文字 | `center` |
| OCR 长文本行 | `left_center` 或 `expand_to_parent_card` |
| POI 卡片 | `card_safe_area`（避开收藏 / 分享）|
| 开关 / 复选 | `right_center` |
| 抽屉 handle | `handle_center` |
| 地图 marker | 模板中心 + 下方锚点修正 (`offset_dp=(0, -8)`) |

## 5. 多证据合成的内部行为

`Locator.resolve(screen)` 按 source 顺序逐个尝试：

- 命中即返回 `Element`，`evidences` 字段记录命中链；
- 全部 source 都 miss 才返回 `None`；
- `require_visible()` 会过滤 `visible=false` 的 XML 节点；
- `in_region_normalized_1000(n_x1, n_y1, n_x2, n_y2)` **【推荐】** 限制在归一化区域内查找，使用 1000×1000 坐标系（左上(0,0)，右下(1000,1000)），与 snap/crop/find MCP 工具坐标体系一致，跨设备兼容；
- `in_region(BBox(x1,y1,x2,y2))` 使用绝对像素坐标，**仅在已知精确像素坐标场景下使用**，跨设备时需手动换算（VIGIL-LINT-013 会 warning 提示）。

失败 case 的 evidence 包里会保留 `locator_chain`，便于事后排查到底是哪一种证据 miss。

## 6. 截图与稳定等待

- `ctx.capture(stable=True)` 表示调用方已确认页面静止；
- 不确定时先 `ctx.wait_until_stable(min_frames=3, diff_threshold=200)` 再 capture；
- 等待文字消失：`vigil_toolbox.wait.wait_until_text_disappears(ctx, r"加载中")`；
- 等待页面切换：`ctx.expect_page_changed()` 或 `wait.wait_until_page_changed(ctx, baseline)`。

**禁止**：`time.sleep(...)`、`for i in range(N): pass` 这类 busy wait。

## 7. OCR / YOLO / 模板的预算

| 项目 | 默认预算 | 备注 |
|---|---|---|
| 单 case OCR 帧数 | ≤ 30 | 多于 30 帧时收紧 capture 频率或加缓存 |
| 单 case 模板调用 | ≤ 50 | 同 screen 下同名模板自动缓存 |
| 模板资产生成阶段 OmniParser 调用 | ≤ 2 | 仅用于识别 bbox 并裁剪保存模板；正常运行不得反复调用 |

OCR 默认使用 `RapidOCR`：`screen.ocr_lines` 经 `RapidOCRBackend` 懒加载识别；`vigil_toolbox.ocr.recognize_lines(image_bytes, region=None)` 可直接用于 case 探索和辅助断言。OCR 输出必须按**从左到右，再从上到下**排序，即 `bbox.x1`、`bbox.y1` 升序；如需输出调试文本，使用 `vigil_toolbox.ocr.recognized_text(...)`。

OmniParser 默认使用 `OmniParserBackend`：基于微软 `microsoft/OmniParser-v2.0` 的 icon_detect YOLOv8 权重，首次运行自动从 HuggingFace 下载到 `<项目根>/models/omniparser/`，无需手动指定模型路径。`screen.op_elements` 经 `OmniParserBackend` 懒加载识别。

截图分析封装：

```python
from outputs.vigil_core.perception import screenshot_with_ocr_and_yolo

# 多次调用时传入已实例化 backend，避免重复模型加载
result = screenshot_with_ocr_and_yolo(ctx.driver, ocr_backend=ocr_backend, yolo_backend=yolo_backend)
result.screenshot      # 原始 PNG bytes
result.ocr_lines       # OCRLine(text + bbox)
result.yolo_elements   # OPElement(label/type + bbox) — 来自 OmniParser

# 若需让 LLM / CodeBuddy 以视觉模式查看截图，先保存再 read_file：
p = result.save_screenshot("./log/_debug/step1.png")
# 然后 read_file(p) —— read_file 支持 PNG/JPG 多模态识别，不会把 bytes 当文本 token
```

> **重要**：`result.screenshot` 是 Python `bytes`，直接传给 LLM 会被当作乱码文本 token，无法被视觉理解。
> 要让 CodeBuddy 以图片模式识别截图，必须先调用 `result.save_screenshot(path)` 写盘，再用 `read_file(path)` 读取。

`OCR` / `OmniParser` 都支持传入实例化对象；未传时才局部创建。`screenshot_with_ocr_and_yolo` 默认用双线程并行分析同一张截图。对应 CLI：

```bash
python -m outputs.tools.debug_cli.screenshot_with_ocr
python -m outputs.tools.debug_cli.screenshot_with_yolo
python -m outputs.tools.debug_cli.screenshot_with_ocr_and_yolo
```

OmniParser 首次运行自动下载权重；无 ultralytics 时降级为 Noop 返回空 bbox，不阻断 OCR。OmniParser bbox 只用于辅助裁剪模板资产或失败定位，不作为运行时直接点击策略。

模板默认使用 `OpenCVTemplateBackend`：基于 `cv2.matchTemplate` 多尺度匹配（默认尺度 `[1.0, 0.85, 0.7, 1.15]`），自动遍历 `<name>.png` + 所有 `<name>__*.png` 变体并做 NMS。模板资产按以下顺序查找：
1. `${VIGIL_TEMPLATE_ROOT}`（环境变量，可多目录）
2. `<project_root>/outputs/specs/assets/templates/`（全局，**推荐**）
3. `<project_root>/assets/templates/`（兜底）
4. case 私有 `assets/templates/`（通过 `OpenCVTemplateBackend(search_dirs=[...])` 显式指定）

资产生成（裁剪）/ 验证（命中得分）必须用：
- `python -m outputs.tools.debug_cli.crop --name X --bbox x1,y1,x2,y2 [--dest global|case-private]`
- `python -m outputs.tools.debug_cli.template --name X [--threshold 0.6] [--region ...]`

`run_case.py` 会在 `summary.json` 输出每次执行的耗时分位，超出预算时报告中标红。
