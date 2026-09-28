# iOS / Android 平台差异参考手册

> 本文档汇总 iOS (AppiumIOSDriver) 与 Android (AdbDriver) 在 UI 自动化测试中的全部差异，
> 供 case 编写、跨平台迁移、lint 规则开发时参考。

---

## 1. 驱动层差异总表

| 维度 | Android (AdbDriver) | iOS (AppiumIOSDriver) | case 编写影响 |
|------|---------------------|----------------------|-------------|
| **底层引擎** | adb + uiautomator2 | Appium + XCUITest + WDA | iOS 多一层 Appium 中间层，操作延迟略高 |
| **截图通道** | scrcpy 持久流 (~30ms) | WDA MJPEG 持久流 (~50-100ms) | iOS 截图略慢但可接受 |
| **XML 树** | uiautomator dump | WDA page_source (XCUIElementType*) | XML 标签名不同（见 §3） |
| **坐标体系** | 截图像素 = UI 像素 (1:1) | 截图像素 ≠ window point (有 scale) | iOS 需 CoordinateTransform 转换 |
| **冷启动** | `force-stop` → `monkey launch` | `terminate_app` → `activate_app` | API 不同但 ctx 统一封装 |
| **App 标识** | `app_package` = `com.tencent.map` | `app_bundle_id` = `com.tencent.sosomap.dailybuild` | CASE_META 字段不同 |
| **返回键** | `ctx.press_back()` ✅ | `ctx.press_key("BACK")` ❌ NotImplementedError | iOS 必须定位"返回"按钮 |
| **shell 命令** | `ctx.driver.shell()` ✅ | ❌ NotImplementedError | iOS 无 ADB 旁路 |
| **pinch_u2** | `ctx.pinch_out_u2()` ✅ | ❌ NotImplementedError | iOS 用 `ctx.pinch_out()` (W3C Actions) |
| **pinch (W3C)** | `ctx.pinch_out()` ✅ (u2 touch) | `ctx.pinch_out()` ✅ (W3C Actions) | API 相同但底层实现不同 |
| **input_text** | Yosemite IME / ADB 剪贴板 | `mobile: type` → `set_value` → `send_keys` → `mobile: keys` 降级链 | iOS 方式A tap聚焦+input_text；方式B target元素直输 send_keys |
| **schema 跳转** | `am start -d <url>` | `mobile: deepLink` (需 bundleId) | ctx.open_schema 统一封装 |
| **录屏** | scrcpy --record | MJPEG 帧收集 → cv2 VideoWriter | API 相同，底层不同 |

---

## 2. CASE_META 差异

### Android (case.py)

```python
CASE_META = {
    "platform": "android",          # 可省略，默认 android
    "app_package": "com.tencent.map",
    # ... 其他字段
}
```

### iOS (case_ios.py)

```python
CASE_META = {
    "platform": "ios",              # 必须声明
    "app_bundle_id": "com.tencent.sosomap.dailybuild",
    "source_case": "case.py",       # 迁移自 Android 时填写
    "migration": {                  # 迁移元数据
        "source_updated_at": "2026-07-17 18:00:00",
        "migration_version": 1,
        "status": "draft",          # draft → verified_once → active
    },
    # ... 其他字段与 Android 相同
}
```

---

## 3. XML 树差异

### Android (uiautomator dump)

```xml
<node bounds="[0,0][1080,2400]" content-desc="探索按钮"
      resource-id="com.tencent.map:id/tab_explore"
      text="探索" class="android.widget.TextView" clickable="true" />
```

- 定位方式: `find.xml(rid="com.tencent.map:id/tab_explore")` 或 `find.xml(desc="探索按钮")`
- `bounds` 属性: `[x1,y1][x2,y2]` 像素坐标
- `resource-id`: Android 专属，iOS 无此概念

### iOS (WDA page_source)

```xml
<XCUIElementTypeApplication type="XCUIElementTypeApplication" name="被测应用" label="被测应用">
  <XCUIElementTypeButton type="XCUIElementTypeButton" name="探索按钮" label="探索按钮" enabled="true" visible="true" x="333" y="2280" width="255" height="156"/>
</XCUIElementTypeApplication>
```

- 定位方式: `find.xml(desc="探索按钮")` (name/label 属性 → desc)
- `x/y/width/height` 属性: window point 坐标 (非截图像素)
- **无 `resource-id`**: iOS 没有 resource-id，用 accessibility label (`name`/`label` 属性) 替代
- **无 `text` 属性**: iOS 用 `label` 或 `value` 属性替代，框架 `find.xml(text=...)` 会匹配 `label`

### 关键差异总结

| 属性 | Android | iOS | find.xml 参数 |
|------|---------|-----|-------------|
| resource-id | ✅ `com.tencent.map:id/xxx` | ❌ 无 | `rid=` (仅 Android) |
| content-desc / accessibility | `content-desc` | `name` / `label` | `desc=` (跨平台) |
| text | `text` | `label` / `value` | `text=` (跨平台) |
| 坐标 | `bounds="[x1,y1][x2,y2]"` | `x/y/width/height` | 框架自动转换 |
| clickable | `clickable="true"` | `enabled="true" visible="true"` | 框架自动过滤 |

---

## 4. API 差异与替代方案

### 4.1 返回导航

| 场景 | Android | iOS 替代方案 |
|------|---------|-------------|
| 系统返回键 | `ctx.press_back()` | ❌ 不可用 |
| 返回上一页 | `ctx.press_back()` | 定位"返回"按钮: `find.xml(desc=r"返回")` → `ctx.tap(back_btn)` |
| 返回首页 | `ctx.press_back()` 多次 | `ctx.terminate_and_launch_app()` 冷启动兜底 |
| 返回探索页 | `ctx.press_back()` + tab 切换 | 找底部"探索"Tab: `find.xml(desc=r"探索按钮")` → `ctx.tap(tab)` |

**iOS 返回导航标准模式**:

```python
# 模式 1: 定位返回按钮（首选）
screen = ctx.capture()
back_btn = (find.xml(desc=r"返回")
            .or_xml(text=r"返回")
            .or_text(r"返回").resolve(screen))
if back_btn is not None:
    ctx.tap(back_btn, name="tap_back",
            description="[locator=L1+L2 ios_accessibility+text_ocr] 返回上一页")

# 模式 2: 冷启动兜底（返回按钮找不到时）
ctx.terminate_and_launch_app(
    description="[locator=L1 ios_app_lifecycle] 冷启动兜底回首页"
)
wait.wait_for_text(ctx, HOME_ANCHOR, max_wait_seconds=12)
```

### 4.2 等待策略

| API | Android | iOS | 推荐 |
|-----|---------|-----|------|
| `ctx.wait_until_stable()` | ✅ 可用 (但 lint-016 禁止) | ✅ 可用 (但 lint-016 禁止) | ❌ 双平台均禁止 |
| `wait.wait_for_text()` | ✅ | ✅ | ✅ 首选 |
| `wait.wait_for_text_gone()` | ✅ | ✅ | ✅ 首选 |
| `wait.wait_until_text_appears()` | ✅ (lint-011 禁止) | ✅ (lint-011 禁止) | ❌ 双平台均禁止 |

**iOS 特殊注意事项**:
- iOS 地图等持续动画页面，`ctx.wait_until_stable()` 会打满超时（与 Android 相同）
- iOS WDA 的 `waitForQuiescence` 已在 capabilities 中关闭 (`False`)，操作不会等待 UI 静止
- `wait.wait_for_text()` / `wait.wait_for_text_gone()` 默认 `in_xml=True` 即可，无需手动设 False
  - 这两个 API 只做文本检测（不 tap），不存在 WDA 坐标越界 crash 风险
  - XML 匹配比 OCR 更精准（无 OCR 误读），且能匹配 accessibility-only label（无可见文本）
  - `in_xml=False` 会 `skip_xml=True` 跳过整个 XML dump，丢失 XML 通道，反而更慢更不准

### 4.2.1 iOS WDA 坐标系问题与 in_xml 选择策略

iOS WDA `page_source` 中的 `x/y/width/height` 是 **容器坐标系**（含 scroll 偏移），非屏幕绝对坐标。
当元素在滚动容器内且未滚动到视口时，XML 坐标转换后可能超出屏幕范围，导致 `tap()` crash WDA。

**关键区分：检测 vs tap**

| 场景 | `in_xml` | 原因 |
|------|---------|------|
| `wait.wait_for_text()` 纯检测（不 tap 返回值） | **`True`**（默认） | 不 tap → 无 crash 风险 → XML 更快更准 |
| `wait.wait_for_text_gone()` 纯检测 | **`True`**（默认） | 同上 |
| `wait.wait_for_text()` + 后续 `tap(hit.element)`，元素在**固定区域**（Tab栏/导航栏/弹窗按钮） | **`True`** | 固定区域坐标正确 |
| `wait.wait_for_text()` + 后续 `tap(hit.element)`，元素在**滚动容器内** | **`False`** | 滚动容器坐标可能越界 → 用 OCR 坐标（截图像素，安全） |
| `find.xml()` + `tap()`，元素在**固定区域** | 正常使用 `find.xml()` | 无坐标问题 |
| `find.xml()` + `tap()`，元素在**滚动容器内** | 用 `find.text()` OCR 定位 | OCR bbox 是截图像素坐标，安全 |

### 4.3 手势操作

| 操作 | Android | iOS | 说明 |
|------|---------|-----|------|
| 单击 | `ctx.tap(elem)` | `ctx.tap(elem)` | 完全一致 |
| 双击 | `ctx.double_tap(elem)` | `ctx.double_tap(elem)` | 完全一致 |
| 长按 | `ctx.long_press(elem)` | `ctx.long_press(elem)` | 完全一致 |
| 滑动 | `ctx.swipe(x1,y1,x2,y2)` | `ctx.swipe(x1,y1,x2,y2)` | 完全一致 |
| 双指放大 (u2) | `ctx.pinch_out_u2()` | ❌ | iOS 用 W3C Actions 版本 |
| 双指放大 (W3C) | `ctx.pinch_out()` | `ctx.pinch_out()` | API 相同，底层不同 |
| 双指缩小 (u2) | `ctx.pinch_in_u2()` | ❌ | iOS 用 W3C Actions 版本 |
| 双指缩小 (W3C) | `ctx.pinch_in()` | `ctx.pinch_in()` | API 相同，底层不同 |

### 4.4 文本输入

| 平台 | 方式A (tap聚焦+input_text) | 方式B (target元素直输) |
|------|---------------------------|----------------------|
| Android | tap → Yosemite IME / ADB 剪贴板 | tap(target) → Yosemite IME（自动 fallback） |
| iOS | `mobile: type`（对 firstResponder 直接输入） | `el.send_keys(text)`（appium 原生，追加写入） |

**iOS 降级链**:
- 方式A: `mobile: type` → `set_value` → `send_keys(active_element)` → `mobile: keys`
- 方式B: `el.send_keys()` → `el.set_value()` → `tap(el)+mobile: type`

**注意**: iOS 方式B 的 `send_keys` 为追加写入（非替换），如需替换语义应先 clear 或使用方式A。

**lint 规则**: 双平台均禁止 `ctx.driver._shell("am broadcast -a ADB_INPUT_TEXT ...")` (VIGIL-LINT-015)，必须用 `ctx.input_text()`。iOS 额外校验 VIGIL-IOS-008（禁止绕过 ctx 调 driver.input_text）、VIGIL-IOS-009（input_text 缺少 description 告警）。

---

## 5. Lint 规则差异

### 通用规则（双平台均适用）

| 规则 | 说明 |
|------|------|
| VIGIL-LINT-001 | 禁止裸坐标 (需 `# lint:allow-raw-xy`) |
| VIGIL-LINT-002 | 禁止 `time.sleep()` |
| VIGIL-LINT-006 | CASE_META 必须含 id/title/domain/pages/author/created_at/updated_at |
| VIGIL-LINT-011 | 禁止旧版 wait API (`wait_until_text_appears` 等) |
| VIGIL-LINT-012 | `ctx.expect` 必须带 screen/element/label |
| VIGIL-LINT-016 | 禁止 `ctx.wait_until_stable` |

### iOS 专属规则（仅 case_ios.py 触发）

| 规则 | 严重级别 | 说明 |
|------|---------|------|
| VIGIL-IOS-001 | critical | CASE_META 必须声明 `platform='ios'` |
| VIGIL-IOS-002 | critical | 必须包含 `app_bundle_id` |
| VIGIL-IOS-003 | critical | 禁止直接 import appium/uiautomator2 |
| VIGIL-IOS-004 | critical | 禁止 `ctx.press_back()` / `ctx.pinch_out_u2()` / `ctx.pinch_in_u2()` / `ctx.press_key("BACK")` |
| VIGIL-IOS-005 | critical | 禁止 `ctx.driver.shell()` / `ctx.driver._shell()` |
| VIGIL-IOS-006 | critical | 禁止访问 `ctx.driver._driver` |
| VIGIL-IOS-007 | critical | 禁止包含 Android 专属标识 (`com.tencent.map:id/`, `adb`, `uiautomator2` 等) |

---

## 6. 跨平台迁移指南

### 6.1 Android → iOS 迁移清单

从 `case.py` (Android) 迁移到 `case_ios.py` (iOS) 时，逐项检查：

| # | 检查项 | Android 写法 | iOS 替代写法 |
|---|--------|-------------|-------------|
| 1 | CASE_META.platform | `"android"` 或省略 | `"ios"` |
| 2 | CASE_META.app_package | `"com.tencent.map"` | 删除，改用 `app_bundle_id` |
| 3 | CASE_META.app_bundle_id | 无 | `"com.tencent.sosomap.dailybuild"` |
| 4 | CASE_META.source_case | 无 | `"case.py"` (迁移来源) |
| 5 | CASE_META.migration | 无 | 添加 migration 字段 |
| 6 | `ctx.press_back()` | 直接使用 | 定位"返回"按钮 或 冷启动兜底 |
| 7 | `find.xml(rid="com.tencent.map:id/xxx")` | 直接使用 | 改用 `find.xml(desc="xxx")` 或 `find.text("xxx")` |
| 8 | `ctx.pinch_out_u2()` / `ctx.pinch_in_u2()` | 直接使用 | 改用 `ctx.pinch_out()` / `ctx.pinch_in()` |
| 9 | `ctx.wait_until_stable()` | 已禁止但可能存在 | 改用 `wait.wait_for_text()` / `wait.wait_for_text_gone()` |
| 10 | `WS["page_transition"]` 等 wait spec | 可能有 | 全部替换为 v2 wait API |
| 11 | docstring 中的 Android 标识 | 可能有 | 移除 `com.tencent.map:id/`、`adb`、`uiautomator2` 等标识 |
| 12 | `lifecycle.setup(go_home=True)` | 冷启动到首页 | iOS 用 `go_home=False`，手动 `ctx.terminate_and_launch_app()` |
| 13 | 授权弹窗处理 | Android 可能没有 | iOS 可能有隐私授权弹窗（如"授权足迹服务"），需额外处理 |
| 14 | `from ... import WAIT_SPECS as WS` | 可能有 | 移除不再使用的 WS import |

### 6.2 iOS → Android 迁移清单

从 `case_ios.py` (iOS) 迁移到 `case.py` (Android) 时，逐项检查：

| # | 检查项 | iOS 写法 | Android 替代写法 |
|---|--------|---------|----------------|
| 1 | CASE_META.platform | `"ios"` | `"android"` 或省略 |
| 2 | CASE_META.app_bundle_id | 有 | 删除，改用 `app_package` |
| 3 | CASE_META.source_case | 有 | 删除 |
| 4 | CASE_META.migration | 有 | 删除 |
| 5 | 返回导航: 定位"返回"按钮 | 必须用 | 可简化为 `ctx.press_back()` |
| 6 | `find.xml(desc="xxx")` | 主要定位方式 | 可补充 `find.xml(rid="com.tencent.map:id/xxx")` |
| 7 | `ctx.pinch_out()` | W3C Actions | 可用 `ctx.pinch_out_u2()` (更高效) |
| 8 | `wait.wait_for_text()` | v2 API | 保持不变 (Android 也推荐 v2) |
| 9 | `lifecycle.setup(go_home=False)` | 手动冷启动 | 可用 `go_home=True` (自动冷启动到首页) |
| 10 | 授权弹窗处理 | 可能有 | Android 通常没有，可移除 |

### 6.3 迁移验证流程

```
1. 复制源 case → 目标平台文件名 (case.py ↔ case_ios.py)
2. 按 §6.1 或 §6.2 清单逐项转换
3. 执行 lint 检查:
   PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-script-authoring/scripts/lint_case.py <目标文件>
4. 连接目标平台设备，执行单步调试
5. 全跑验证:
   PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-script-authoring/scripts/run_case.py <目标文件> --driver <adb|appium> --device-id <id> --runs 1
6. 更新 CASE_META.lifecycle → "active"
```

---

## 7. iOS 专属注意事项

### 7.1 首次进入功能页的授权弹窗

iOS 首次进入某些功能页（如轨迹/足迹）时，会弹出隐私授权对话框，Android 通常不会。

**处理模式**:

```python
# 点击"我的轨迹"后，检测并处理授权弹窗
auth_screen = ctx.capture()
auth_btn = (find.xml(desc=r"同意授权并开启")
            .or_xml(text=r"同意授权并开启")
            .or_text(r"同意授权并开启").resolve(auth_screen))
if auth_btn is not None:
    ctx.tap(auth_btn, name="tap_authorize",
            description="[locator=L1+L2 ios_accessibility+text_ocr] 同意授权")
    wait.wait_for_text_gone(ctx, re.compile(r"授权足迹服务|同意授权并开启"),
                            max_wait_seconds=5)
```

### 7.2 底部 Tab 栏定位差异

| 平台 | Tab 定位方式 | 示例 |
|------|------------|------|
| Android | `find.xml(rid="com.tencent.map:id/tab_explore")` | resource-id 精确匹配 |
| iOS | `find.xml(desc=r"探索按钮")` | accessibility label 匹配 |

### 7.3 坐标体系

iOS 的截图分辨率与 window rect 尺寸不同（Retina scale factor），框架已通过 `CoordinateTransform` 自动处理。但编写 case 时需注意：
- `ctx.tap(elem)` 传入的 Element 已包含正确的像素坐标（框架自动转换）
- `ctx.swipe(x1, y1, x2, y2)` 传入的坐标是截图像素坐标（与 Android 一致）
- `find.text(...)` 返回的 bbox 是截图像素坐标（与 Android 一致）

### 7.4 WDA 性能优化

iOS 驱动已内置以下优化（无需 case 关心）：
- `waitForQuiescence: False` — 不等待 UI 静止
- `simpleIsVisibleCheck: True` — 简化可见性检查
- MJPEG 持久流 — 截图 < 100ms
- WDA 直连 HTTP — XML dump 绕过 Appium 中间层

### 7.5 iOS 不支持的操作

| 操作 | 原因 | 替代方案 |
|------|------|---------|
| `ctx.press_back()` | iOS 无全局 BACK 键 | 定位"返回"按钮 |
| `ctx.press_key("BACK")` | 同上 | 同上 |
| `ctx.pinch_out_u2()` | uiautomator2 专属 | `ctx.pinch_out()` (W3C Actions) |
| `ctx.pinch_in_u2()` | 同上 | `ctx.pinch_in()` (W3C Actions) |
| `ctx.driver.shell()` | 无 ADB | 不适用 |
| `ctx.driver._shell()` | 无 ADB | 不适用 |

---

## 8. 设备连接差异

### Android

```bash
# MCP 工具
session_start(kind="adb")

# CLI
PYTHONPATH=. .venv/bin/python -m outputs.tools.debug_cli.session start --kind adb

# run_case.py
PYTHONPATH=. .venv/bin/python .../run_case.py <case_path> --driver adb --device-id <serial> --runs 1
```

### iOS

```bash
# MCP 工具
session_start(kind="appium", device_id="<UDID>")

# CLI
PYTHONPATH=. .venv/bin/python -m outputs.tools.debug_cli.session start --kind appium --device-id <UDID>

# run_case.py
PYTHONPATH=. .venv/bin/python .../run_case.py <case_path> --driver appium --device-id <UDID> --runs 1
```

### 设备标识差异

| 平台 | 标识类型 | 格式 | 获取方式 |
|------|---------|------|---------|
| Android | serial | `cej7tsvkucwoy9pj` | `adb devices` |
| iOS | UDID | `<ID>-<HEX>` | `idevice_id -l` / MCP `list_devices` |
