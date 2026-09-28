# lint-rules.md

> `lint_case.py` 强制规则全集（与 `scripts/lint_case.py` 实现一一对应）。

## 错误级（必须修）

### VIGIL-LINT-001：禁止裸坐标点击

```python
ctx.tap((540, 1200))      # ❌
ctx.long_press((100, 100))# ❌
```

理由：裸坐标依赖分辨率 / 主题 / 字号，多次执行不稳定。

正确写法：

```python
search_box = find.xml(rid="...").or_text(r"^搜索")
ctx.tap(search_box)

# 或
ctx.tap(elem.click_target(prefer="card_safe_area"))
```

如果确实只能走 L5 坐标兜底（例如结构、文字、模板和自定义策略都不可用），全文件加 pragma 关闭检查：

```python
# lint:allow-raw-xy
ctx.tap((540, 1200))
```

并在 CASE_META 注释里写清楚原因。

---

### VIGIL-LINT-002：禁止裸 `time.sleep`

```python
time.sleep(2)             # ❌
```

理由：sleep 是经验性等待，不可解释，多次执行行为不一致。

正确写法（**首选返回 `ElemHit` 的新 API**，便于 `ctx.expect` 输出 annotated 断言截图）：

```python
ctx.wait_until_stable()

# 等待文字出现（新 API，返回 ElemHit）
hit = wait.wait_for_text(ctx, r"线路|开往", max_wait_seconds=8)
ctx.expect(hit, "未进入线路详情页",
           screen=hit.screen, element=hit.element, label="线路标题可见")

# 等待文字消失
gone = wait.wait_for_text_gone(ctx, r"加载中", max_wait_seconds=10)
ctx.expect(gone, "加载未消失", screen=gone.screen, label="加载已消失")

# 等待页面变化
baseline = ctx.capture()
ctx.tap(btn)
chg = wait.wait_for_page_change(ctx, baseline, max_wait_seconds=5)
ctx.expect(chg, "点击后页面未变化", screen=chg.screen, label="页面已跳转")
```

> ⚠️ 旧 API `wait.wait_until_text_appears` / `wait_until_text_disappears` /
> `wait_until_page_changed` 仅返回 `bool`，命中 **VIGIL-LINT-011 (critical)**，
> 失败时无法生成 annotated 断言截图，证据链断裂；新代码禁用。

---

### VIGIL-LINT-003：禁止用模板匹配文字

```python
find.template("text_meishi")      # ❌
find.template("ranking_meishi")   # ❌
```

理由：文字会变（字体 / 字号 / 主题 / 抗锯齿），OCR 才是文字识别的稳定路径。

正确写法：

```python
find.text(r"美食|榜")
find.template("ranking_card_icon")  # ✅ 模板只用于图形元素
```

---

### VIGIL-LINT-004：禁止使用 OmniParser `index`

```python
target = screen.op_elements[0].index   # ❌
```

理由：OP 元素顺序在不同推理批次会抖动；只能用 bbox / type。

正确写法：

```python
icons = perception.detect_icon_buttons(region, op_elements=screen.op_elements)
target = perception.choose_by_anchor(icons, near_text="我的位置", near_lines=screen.ocr_lines)
```

---

### VIGIL-LINT-006：CASE_META 必须存在且字段齐全

`id / title / domain / pages` 必填，`stability_budget / time_budget / env` 强烈建议。

---

## 严重不推荐级（critical，影响证据链；新生成 case 必须避免）

> 默认不阻塞退出码（考虑存量），但建议新生成 case 加 `--fail-on critical` 强制阻塞：
>
> ```bash
> PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-script-authoring/scripts/lint_case.py path/to/case.py --fail-on critical
> ```

### VIGIL-LINT-011：禁用旧版 wait API（仅返回 bool）

```python
ok = wait.wait_until_text_appears(ctx, ANCHOR, max_wait_seconds=15)   # ❌
ctx.expect(ok, "Then N 失败")
```

理由：旧 API 只返回 `bool`，**没有 screen / element**。失败时
`ctx.expect` 无法生成执行后的 assert 截图标注，证据链断裂；
失败定位只能依靠字符串原因，影响后续用例修复与回放。

正确写法（统一走 `ElemHit`）：

```python
hit = wait.wait_for_text(ctx, ANCHOR, max_wait_seconds=15)
ctx.expect(hit, "Then N 失败: <语义>",
           screen=hit.screen, element=hit.element,
           label="<断言可视化标注>")
```

替换关系：

| 旧 API | 新 API（推荐） | 返回值 |
|---|---|---|
| `wait_until_text_appears` | `wait_for_text` | `ElemHit(ok, screen, element)` |
| `wait_until_text_disappears` | `wait_for_text_gone` | `ElemHit(ok, screen, None)` |
| `wait_until_page_changed` | `wait_for_page_change` | `ElemHit(ok, screen, None)` |

详见 `outputs/vigil_toolbox/wait.py` 顶部 docstring 与 `ElemHit` 类文档。

---

### VIGIL-LINT-012：`ctx.expect` 简单用法（位置 + 关键字参 ≤ 3 且未带 `screen/element/label`）

```python
ok = wait.wait_for_text(ctx, ANCHOR)
ctx.expect(ok, "Then N 失败")          # ❌ 没有 screen / element
```

理由：仅传一个布尔/对象 + 字符串原因，失败时不会落 annotated 截图标注，
失败定位与人工 review 都缺乏视觉证据。

正确写法：

```python
hit = wait.wait_for_text(ctx, ANCHOR, max_wait_seconds=8)
ctx.expect(hit, "Then N 失败: <语义>",
           screen=hit.screen, element=hit.element,
           label="<断言可视化标注>")
```

> 即使是 `find().resolve(screen)` 路径，也建议显式带上 `screen=screen, element=elem`，
> 让证据链覆盖到每一处断言。

---

## 警告级（应修）

### VIGIL-LINT-013：`in_region(BBox(...))` 使用绝对像素坐标（建议改用归一化）

```python
find.xml(desc="开始导航").in_region(BBox(0, 1300, 1080, 2340))   # ⚠️ 绑定分辨率
```

理由：绝对像素坐标与设备分辨率绑定（1080p vs 720p 差异大），多设备/多分辨率场景下易偏移。

**优先改用 `in_region_normalized_1000`**：使用与 snap/crop/find MCP 工具一致的 **1000×1000 归一化坐标系**（左上(0,0)，右下(1000,1000)），框架 `resolve(screen)` 时自动换算为实际像素坐标。

```python
# ✅ 推荐：归一化坐标，跨设备兼容
find.xml(desc="开始导航").in_region_normalized_1000(0, 556, 1000, 1000)

# ✅ 更多示例
find.xml(desc="开始导航").or_text(r"开始导航") \
    .in_region_normalized_1000(0, 600, 1000, 1000)      # 屏幕下 40% 区域

find.template("my_location_icon") \
    .in_region_normalized_1000(700, 650, 1000, 1000)    # 右下角 30%×35%

find.xml(rid="toolbar_back_btn") \
    .in_region_normalized_1000(0, 0, 200, 150)          # 左上角导航栏区域
```

归一化坐标可以直接从 MCP 工具返回的 bbox 读取，无需手动换算：

| 区域 | 归一化 bbox |
|---|---|
| 顶部导航栏 | `0, 0, 1000, 150` |
| 屏幕上半部分 | `0, 0, 1000, 500` |
| 屏幕下半部分 | `0, 500, 1000, 1000` |
| 底部 BottomSheet | `0, 650, 1000, 1000` |
| 右下角按钮区 | `700, 700, 1000, 1000` |
| 左上角返回按钮 | `0, 0, 200, 150` |

---

### VIGIL-LINT-005：关键动作后缺少断言

```python
ctx.tap(search_box)
ctx.input_text("天安门")     # ⚠️ 没有断言确认搜索框已激活
```

理由：稳定性的根基是后置断言；没断言意味着失败时无法定位到具体步骤。

正确写法：

```python
ctx.tap(search_box)
ctx.expect_text_exists(r"搜索地点|搜索商户")
ctx.input_text("天安门")
ctx.expect_text_exists(r"天安门")
```

50 行内有任意一条 `ctx.expect_*` / `assert` 即满足。

---

### VIGIL-IOS-008 / VIGIL-IOS-009：iOS 输入校验

**VIGIL-IOS-008 (critical)**: iOS 用例禁止绕过 Context 直接调用 `ctx.driver.input_text` /
`ctx.driver.input_text_to_element`；必须使用 `ctx.input_text()` 保留 Evidence。

**VIGIL-IOS-009 (warning)**: iOS `ctx.input_text` 缺少 `description` 参数；
输入动作应注明定位策略（方式A tap聚焦后输入 / 方式B target元素直输）。

```python
# ❌ VIGIL-IOS-008 违规
ctx.driver.input_text("天安门")

# ❌ VIGIL-IOS-009 违规（缺少 description）
ctx.input_text("天安门", target=find.xml(desc="搜索输入框"))

# ✅ 合规写法
ctx.input_text("天安门", target=find.xml(desc="搜索输入框"),
               name="input_kw", description="[locator=L1] 元素直输")
```

---

## 推荐做法（lint 不强检，但 review 应当看）

1. **case 私有正则放文件顶部**：用大写 `_PATTERN` 命名；
2. **helper 一律下划线开头**：例如 `_open_search_and_input`；
3. **`@operation` 注释贴 def**：让 `case_index.py` 能扫到；
4. **assets 模板命名带类型后缀**：`search_icon.png` / `ranking_card_icon.png`，避免被误用为文字模板；
5. **每个 step 单一职责**：超过 50 行就拆 helper；
7. **不要在 case 内调 `driver.tap`**：必须经过 `ctx`，否则失败时没有 trace。

---

## 步骤注释级（info，review 应当看）

### VIGIL-LINT-009：When/Then 步骤缺少中文注释

每个 case 步骤块上方应有中文注释，说明本步骤的「动作 + 定位策略 + 断言目标」。注释应简洁，不宜逐行翻译代码。

### VIGIL-LINT-010：case 私有 helper 缺少 docstring

每个 case 私有 helper（下划线开头的方法）必须有 docstring，至少说明用途、输入证据来源、核心规则及返回值。涉及 `L4 custom_script` 的 helper 需说明 `Element.extra["locator_result"]` 的写入方式。
