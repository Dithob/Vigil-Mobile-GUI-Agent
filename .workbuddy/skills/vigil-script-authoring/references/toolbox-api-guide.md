# toolbox-api-guide.md

> `outputs.vigil_toolbox.*` 业务无关 API 摘要。详细签名见各文件。

## layout

bbox 几何 / OCR 行排序 / 父卡片推断。

```python
from outputs.vigil_toolbox import layout

# 几何
layout.horizontal_overlap(a, b) -> int
layout.vertical_overlap(a, b) -> int
layout.is_left_of(a, b, threshold=0) -> bool
layout.is_below(a, b, threshold=0) -> bool

# 排序
layout.sort_top_to_bottom(items)
layout.sort_left_to_right(items)

# 锚点上下左右
layout.ocr_lines_below(anchor_bbox, lines, max_distance=None) -> list
layout.ocr_lines_right_of(anchor_bbox, lines, max_distance=None) -> list

# OCR 行合并 / 父卡片推断
layout.merge_nearby_ocr_lines(lines, y_threshold=12, x_gap=24) -> list
layout.expand_to_parent_card(target_bbox, screen, max_card_height=480) -> Element
layout.group_lines_to_cards(lines, vertical_gap=32) -> list[Element]

# 区域
layout.region_top(screen, h_ratio=0.18) -> BBox
layout.region_right_bottom(screen, w_ratio=0.35, h_ratio=0.35) -> BBox
layout.region_bottom_sheet(screen, h_ratio=0.5) -> BBox
layout.detect_bottom_sheet_state(screen) -> "collapsed"|"half"|"full"|"unknown"
```

### Locator 区域限制（in_region_normalized_1000 推荐）

限定 Locator 在某个区域内匹配元素，有两种写法：

```python
# ✅ 推荐：1000×1000 归一化坐标（与 snap/crop/find MCP 工具坐标体系一致）
find.xml(desc="开始导航").in_region_normalized_1000(0, 600, 1000, 1000)   # 屏幕下 40%
find.template("my_location_icon").in_region_normalized_1000(700, 650, 1000, 1000)  # 右下角

# ⚠️ 不推荐：绝对像素坐标（绑定分辨率，跨设备易偏移，VIGIL-LINT-013 会 warning）
find.xml(desc="开始导航").in_region(BBox(0, 1300, 1080, 2340))
```

`in_region_normalized_1000(n_x1, n_y1, n_x2, n_y2)` 在 `resolve(screen)` 时自动根据 `screen.width / screen.height` 换算为像素坐标；`in_region(BBox(...))` 接受绝对像素坐标。

常用归一化区域速查：
| 区域 | 归一化 bbox |
|---|---|
| 顶部导航栏 | `0, 0, 1000, 150` |
| 屏幕下半部分 | `0, 500, 1000, 1000` |
| 底部 BottomSheet | `0, 650, 1000, 1000` |
| 右下角按钮区 | `700, 700, 1000, 1000` |

## click_target

把 Element / bbox 转为稳定点击坐标。

```python
from outputs.vigil_toolbox import click_target as ct

ct.build_click_target(element, prefer="center", offset_dp=None,
                      expand_to_parent_card=False) -> ClickTarget
ct.safe(element) -> ClickTarget   # 默认走 card_safe_area
```

策略：`center / left_center / right_center / top_center / bottom_center / card_safe_area / row_left_center / handle_center`。

## ocr

OCR 文本规范化与类型化判断。

```python
from outputs.vigil_toolbox import ocr

ocr.normalize_text(text) -> str          # 全半角 / 错字纠正
ocr.looks_like_distance(text) -> bool
ocr.looks_like_time(text) -> bool
ocr.looks_like_price(text) -> bool
```

OCR 实际识别默认走 `RapidOCRBackend`，可用于 case 探索、辅助定位和断言调试：

```python
ocr.recognize_lines(image_bytes, region=None) -> list[OCRLine]
ocr.sort_ocr_lines(lines) -> list[OCRLine]
ocr.recognized_text(image_bytes, region=None) -> str
```

输出顺序固定为**从左到右，再从上到下**（`bbox.x1`、`bbox.y1` 升序）。`recognized_text(...)` 会按该顺序用换行拼接 OCR 文字，便于写入探索日志或失败证据摘要。

## template

模板匹配辅助。

```python
from outputs.vigil_toolbox import template

template.best_hit(hits) -> TemplateHit | None
template.filter_in_region(hits, region) -> list[TemplateHit]
```

> 注：实际 `screen.templates(name)` 调用走 `vigil_core.perception.template_backend`，初版默认是 `NoopTemplateBackend`，工程化时通过 `set_default_template_backend(backend)` 注入 cv2 实现。

## vlm（L3 vlm_visual 大模型视觉识别）

XML / OCR / 模板匹配（L1~L3）无法覆盖的**视觉语义识别**统一入口。底层 CodeBuddy CLI
subprocess + VLM 大模型（默认 `hy4-preview`，env `VIGIL_VLM_MODEL` / `VIGIL_VLM_TIMEOUT` /
`CODEBUDDY_BIN` 可覆盖；认证依赖 CLI 本地登录态）。单次调用 10-60s，**慎用于高频定位链**。

**适用场景**：Canvas/OpenGL 自绘图形（自车标/定位光圈/车速圈，不在 XML 树、OCR 不可识别）、
路线视觉语义（已行驶路线灰色轨迹/虹吸线颜色）、底图渲染质量、跨截图时序对比（多图联合分析）。

**图片输入**统一支持：`Screen`（ctx.capture() 产物）/ PNG `bytes` / 本地文件路径（离线分析
用例的采集器截图）/ 上述的 `List`（多图联合分析）。

```python
from outputs.vigil_toolbox import vlm

# ① 是非性视觉验证 —— 自动接 ctx.expect 证据链 + 绿框标注证据截图
vlm.verify(ctx, screen, "图中导航路线是否存在已行驶路段显示为灰色的轨迹?",
           label="行驶过路线灰色")
# 非确定性场景: soft=True 软断言(不抛异常) + element 传 VLM 定位结果以绿框标注
vlm.verify(ctx, image_path, question, soft=True, element=elem, label="自车标位置")

# ② 自然语言定位 → 像素坐标 Element（可直接 ctx.tap）
elem = vlm.locate_first(screen, "自车标: 蓝色圆形图标内含白色箭头, 位于高亮规划路线上")
vlm.tap(ctx, "地图右下角指南针图标")  # 定位+点击一体

# ③ 开放式问答 / 多图联合对比（schema 自行约定输出 JSON 结构）
answer = vlm.ask(screen, "页面渲染是否正常?", schema='{"ok": true, "issues": []}')
answer = vlm.ask([path1, path2], "对比两张截图, 导航是否推进?",
                  schema='{"progressed": true, "evidence": "..."}')

# ④ 自定义证据截图（绿框 + banner）
vlm.save_evidence(ctx, image, elements=[elem], label="自车标识别",
                  banner=f"[VLM] conf={elem.score:.2f}", ok=True)
vlm.available()  # CodeBuddy CLI 是否可用（case_setup 前置校验）
```

**Locator 链式集成**（作 L3 兜底层，strategy 标签 `L3 vlm_visual`）：

```python
from outputs.vigil_core import find

elem = (find.xml(desc="退出导航")
        .or_vlm("底部退出导航按钮", min_confidence=0.6)
        .in_region_normalized_1000(0, 800, 1000, 1000)).resolve(screen)
# Screen 级: screen.vlm_locate(target) / screen.vlm_ask(question) / screen.vlm_verify(question)
```

**证据截图**：Screen 输入走 ctx.expect 标准路径（`NNN_verify_M_xxx.png` 绿框标注）；
bytes/文件路径输入自动落盘 `snapshots/vlm_<ok|fail>_<label>_<ts>.png`，banner 含 VLM
判定结果（answer/confidence）与判断依据摘要，element bbox 绿框标注。

**使用约束**：单 case 控制 VLM 调用 ≤6 次（参考 `bike_nav/case_bike_nav_route_info_car_marker`
的 MAX_VLM_SHOTS）；关键断言建议逐张 `soft=True` 软验证 + 聚合硬断言，并把检测 bbox
作为锚定 hint 提供给模型；case_setup 用 `vlm.available()` 前置校验 CLI。

## perception

OCR / 模板结果融合。OmniParser 不作为运行时融合策略，只在模板资产生成/修复阶段辅助识别 bbox 并裁剪保存模板。

```python
from outputs.vigil_toolbox import perception

perception.detect_icon_buttons(region, use_op=True, use_template=True,
                                op_elements=..., template_hits=...) -> list[Element]
perception.choose_by_anchor(candidates, near_text=r"...",
                             near_lines=screen.ocr_lines,
                             max_distance=200) -> Element | None

# 截图分析封装（也可从 outputs.vigil_core.perception 直接导入）
perception.screenshot_with_ocr(driver, ocr_backend=None, region=None) -> ScreenshotAnalysisResult
perception.screenshot_with_yolo(driver, yolo_backend=None, region=None) -> ScreenshotAnalysisResult
perception.screenshot_with_ocr_and_yolo(driver, ocr_backend=None, yolo_backend=None,
                                        region=None, parallel=True) -> ScreenshotAnalysisResult
```

`ScreenshotAnalysisResult` 独立保存 `screenshot`（PNG bytes）、`width`、`height`、`ocr_lines`、`yolo_elements`、`elapsed_ms`、`errors`。不嵌入 `Screen` 对象。多次调用时优先传入已实例化 backend；未传时才局部创建，`ocr_and_yolo` 默认并行分析。OmniParser 首次运行自动从 HuggingFace 下载权重。

## canvas

地图画布通用处理。

```python
from outputs.vigil_toolbox import canvas

canvas.main_canvas_region(screen) -> BBox
canvas.find_marker(screen, template="poi_marker", region=None,
                   near_text=r"...") -> Element | None
```

## wait

稳定等待 (禁止 `time.sleep`)。

```python
from outputs.vigil_toolbox import wait

wait.wait_until_text_appears(ctx, pattern, max_wait_seconds=10.0) -> bool
wait.wait_until_text_disappears(ctx, pattern, max_wait_seconds=10.0) -> bool
wait.wait_until_page_changed(ctx, baseline_screen, max_wait_seconds=5.0) -> bool
```

`ctx` 自身也提供：`ctx.wait_until_stable(min_frames=3, diff_threshold=200)`。

## assertions

业务无关断言。

```python
from outputs.vigil_toolbox import assertions

assertions.assert_distance_like(text)
assertions.assert_time_like(text)
assertions.assert_price_like(text)
assertions.assert_eta_like(text)
```

## ctx 高阶 API（不属于 toolbox，但 case 必用）

```python
ctx.env.lock(city="北京", language="zh-CN", theme="light", font_scale=1.0)
ctx.env.ensure_locked()

ctx.capture(stable=True, settle_ms=0) -> Screen
ctx.wait_until_stable(...)

ctx.tap(target, name=None)              # target: Locator | Element | ClickTarget | (x, y)
ctx.double_tap(target, interval_ms=100) # 双击：连续点击两次，间隔 interval_ms 毫秒（默认 100ms）
ctx.long_press(target, duration_ms=800)
ctx.swipe(x1, y1, x2, y2, duration_ms=300)

# 双指缩放（仅 AdbDriver，需 uiautomator2）
ctx.pinch_out(target, spread=None, spread_ratio=0.35, steps=20, interval_ms=10)
# 双指收拢（仅 AdbDriver，需 uiautomator2）
ctx.pinch_in(target, spread=None, spread_ratio=0.35, steps=20, interval_ms=10)
# 参数说明（方式二 — touch 接口逐步模拟，精细控制）：
#   target       — 缩放区域定位（L1/L2/L3 均可，取 bbox 中心作为手指起点/终点）
#   spread       — 每根手指偏离中心的像素距离；None 时自动取 bbox.width * spread_ratio
#   spread_ratio — spread 自动计算比例（默认 0.35 = bbox宽度35%）
#   steps        — 手势步数，越大越平滑越慢（默认 20 步 ≈ 200ms）
#   interval_ms  — 每步等待时间（毫秒）

# 双指缩放 — uiautomator2 UiObject 风格（方式一，仅 AdbDriver）
ctx.pinch_out_u2(target=None, percent=100, steps=50)
ctx.pinch_in_u2(target=None, percent=100, steps=50)
# 参数说明（方式一 — u2 UiObject.pinch_out/in，更简洁）：
#   target   — 可选；传入 find.xml(rid=...) 时提取 rid 走元素模式；None 时全屏模式
#              等价于：None → d().pinch_out(percent, steps)
#                      find.xml(rid="com.tencent.map:id/map_view") → d(resourceId=rid).pinch_out(...)
#   percent  — 缩放百分比（默认 100），值越大张开/收拢越明显
#   steps    — 手势步数（默认 50 步）
#
# 两种方式对比：
#   方式一 (pinch_out_u2)  — 传 rid 或不传；percent 控制幅度；更简洁
#   方式二 (pinch_out)     — 传任意定位（L1/L2/L3）；spread 像素精确控制；更灵活
#
# ctx.input_text(text, target=None, *, name=None, description="")
#   方式A: 先 tap 元素聚焦，再 input_text(text)
#     ctx.tap(find.xml(desc="搜索输入框"), name="tap_search", description="...")
#     ctx.input_text("天安门", name="input_kw", description="[locator=L1] 聚焦后输入")
#   方式B: 直接对已定位的元素输入（iOS 推荐，target=Locator/Element）
#     ctx.input_text("天安门", target=find.xml(desc="搜索输入框"),
#                    name="input_kw", description="[locator=L1] 元素直输")
#   平台差异:
#     iOS   方式A 底层 mobile:type；方式B 底层 appium send_keys（追加写入）
#     Android 两种方式均底层 tap+Yosemite IME
ctx.input_text(text)
ctx.press_enter()
ctx.press_back()
ctx.open_schema(url)  # 兜底原始 API；优先使用 schema_jump 封装（见 SKILL.md §4.8.1.1）

ctx.expect(condition, message="")
ctx.expect_text_exists(pattern)
ctx.expect_not_text_exists(pattern)
ctx.expect_page_changed(baseline=None)
```

`ctx.driver.shell(...)` 在 ADB 驱动下可用，建议只在确实需要透传时使用，并在注释中写清楚意图与超时。
