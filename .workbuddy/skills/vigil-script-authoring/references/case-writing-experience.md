# 用例编写经验库

> 来自公交冒烟用例实际编写过程中的经验积累。修 case.py 前先读这里。

---

## 原则 1：边探索边编码，不要凭想象写定位器

**错误做法**：对着 UI 截图或记忆，直接在代码里写 `find.xml(desc="xxx")`

**正确做法**：连接设备 → `snap` 看实际 XML/OCR → `find` 验证定位器是否命中 → 再写入代码

```text
Phase 2 循环:
  snap → 看当前页面
  find → 验证 locator 是否命中（观察 source=L1/L2/L3 哪层命中）
  exec_step_with_observ --call _stepN → 正式执行单步
  确认通过 → 回写 case.py
  失败 → 读 error + PAGE STATE + annotated 图 → 修正 → 重新 exec_step
```

**教训来源**：`_step4_verify_bus_routes` 一开始用 `screen.ocr_texts` 报 `AttributeError`，换成 `screen.ocr_lines` 才行；`r"已选中.*公共交通"` 在 OCR 中不命中（OCR 只输出"公共交通"不带"已选中"），改用 `find.xml(desc=...)`。

---

## 原则 2：所有用例通用的代码放 `vigil_toolbox`，禁止复制粘贴

**错误做法**：每个 case.py 复制 50 行弹窗自愈代码（当前 case13~case21 全部如此）

**正确做法**：提取到 `vigil_toolbox/startup.py`，所有用例一行搞定：

```python
def _step0_ensure_home(ctx):
    _ensure_case_meta(ctx)
    startup.ensure_home(ctx)
```

**判断标准**：如果一段代码在 3 个以上 case 中出现，就应该提取到 `vigil_toolbox`。

---

## 原则 3：每个用例第一步必须冷启动 App（`restart_app=True`）

**错误做法**：假设 App 已在首页，"按几次返回键直到首页出现"

```python
# ❌ 不稳定的猜测
for _ in range(5):
    ctx.press_back()
```

**正确做法**：`restart_app=True` 冷启动，彻底消除状态不确定性：

```python
# ✅ 确定性最强（VIGIL-LINT-014: 进首页必须冷启动，禁止 schema 跳首页）
ctx.terminate_and_launch_app(
    description="[locator=L1 structural_locator] 强制重启进入首页"
)
startup.ensure_home(ctx)  # 自动处理弹窗 + 验证首页
```

**为什么**：API 24+（Android 7+）模拟器场景下，`forceStop` 后进程重启，回到确定初始态。按返回键可能因页面栈深度、弹窗拦截等不确定因素导致失败。

---

## 原则 4：文本输入用 `ctx.driver.input_text()`，它有三级兜底

**错误做法**：裸调 `adb shell am broadcast -a ADB_INPUT_TEXT`，Yosemite 失败就死了

```python
# ❌ 无兜底
ctx.driver._adb("shell", "am", "broadcast", "-a", "ADB_INPUT_TEXT", "--es", "msg", "天安门")
```

**正确做法**：框架已有完整的三级降级链：

```python
# ✅ Yosemite → 剪贴板 → uiautomator2 send_keys
ctx.driver.input_text("天安门")
```

**降级链**：
| 优先级 | 方式 | 适用 |
|---|---|---|
| 1 | Yosemite IME broadcast | 中文/特殊字符优先 |
| 2 | ADB 剪贴板 + paste | Yosemite 不可用 |
| 3 | uiautomator2 send_keys | 最后兜底 |

---

## 原则 5：定位器必须有完整的降级链（L1→L2→L3）

**错误做法**：只用一层定位，命不中就崩溃

```python
# ❌ 单层定位
find.xml(text="天安门").resolve(screen)
```

**正确做法**：XML desc → XML text → OCR text 三级降级：

```python
# ✅ 三级降级
find.xml(desc="天安门")
    .or_xml(text="天安门")
    .or_text(r"天安门")
    .resolve(screen)
```

**定位层级速查**：

| 层级 | 策略 | 适用场景 |
|---|---|---|
| L1 `structural_locator` | resource-id / desc | 原生组件、有 accessibility 的按钮 |
| L2 `text_ocr_helper` | OCR 正则匹配 | 动态文字、列表项 |
| L3 `template_visual` | 模板图匹配 | 图标按钮 |
| L4 `custom_script` | case 私有过滤 | 复杂列表 |
| L5 `precise_xy` | 坐标兜底 | 最后手段（需 lint 豁免） |
| L3 `vlm_visual` | VLM 大模型视觉识别（`vigil_toolbox.vlm`） | **颜色/样式/渲染质量/纯图形/多图对比断言的唯一严格手段**（CodeBuddy CLI + hy4-preview，单次 10-60s，单 case ≤6 次调用）；范例见 `bike_nav/case_bike_nav_route_info_car_marker` |

---

## 原则 6：断言用 OCR 不准时，切到 XML desc

**OCR 局限**：`已选中，公共交通` → OCR 可能只输出 `公共交通`（丢失"已选中"前缀）

**对策**：对于"选中态"等结构化信息，优先用 XML 属性：

```python
# ✅ XML desc 比 OCR 更可靠
transit_tab = find.xml(desc=r"已选中.*公共交通").resolve(screen)
ctx.expect(transit_tab is not None, "Tab 未选中")

# ❌ OCR 可能丢失部分文本
ctx.expect("已选中" in ocr_text, ...)
```

---

## 原则 7：检测页面用 `wait_until_xml_stable`，不等固定时间

**错误做法**：`time.sleep(3)` 或 `ctx.wait(duration=3)`

**正确做法**：使用框架的 `wait_until_xml_stable` 等待页面稳定 + 目标元素出现：

```python
# ✅ 元素出现即返回（通常 <2s），最差才等到 max_wait
_, elem = ctx.wait_until_xml_stable(
    find.xml(desc="公交地铁").or_text(r"公交地铁"),
    **WS_XML["xml_element_appears"],  # max=8s
)
```

**常用 WS spec**：
| spec | 适用 | max_wait |
|---|---|---|
| `xml_element_appears` | 单个元素出现 | 8s |
| `xml_list_appears` | 列表/页面加载完成 | 10s |
| `page_transition` | 页面跳转过渡 | 6s |
| `schema_jump` | 冷启动 schema 跳转 | 12s |
| `back_navigation` | 返回上一页 | 4s |

---

## 原则 8：探针函数必须自愈式

**错误做法**：假设调用方一定从上一步的顺序来

**正确做法**：探针开头先检测当前状态，已在目标状态则跳过：

```python
# ✅ 自愈式
def _step0_ensure_home(ctx):
    screen = ctx.capture()
    if find.xml(desc="公交地铁").resolve(screen):
        return  # 已在首页，跳过
    startup.ensure_home(ctx)  # 否则冷启动
```

**原因**：`run()` 内顺序调用探针时 ctx 共享，但 `--call` 单独调试时探针需要独立工作。自愈式探针可以适应任意起始状态。

---

## 原则 9：CASE_META 时间预算要给足

**推荐值**（单 case）：

| 字段 | 推荐值 | 理由 |
|---|---|---|
| `max_case_seconds` | 180 | 冷启动(12s) + 弹窗(15s) + 业务步骤 |
| `max_step_seconds` | 30 | schema_jump 最大 12s，加弹窗处理 |

**不要设太紧**：`max_step_seconds=10` 会导致 schema 冷启动步骤频繁超时。

---

## 原则 10：LOCATOR_STRATEGY_SUMMARY 必须与代码一致

每改一个探针的定位逻辑，必须同步更新 `LOCATOR_STRATEGY_SUMMARY` 中对应条目的 `strategy` 和 `summary`。

做完修改后运行 `lint_case.py` 确保 `description` 中都有 `[locator=Lx strategy]` 标记，且每个 `ctx.tap/schema_jump` 后 50 行内有断言。
