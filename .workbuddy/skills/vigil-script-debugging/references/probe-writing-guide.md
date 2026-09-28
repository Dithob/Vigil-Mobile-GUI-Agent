# 临时探针编写指南

## 概述

生成用于 Figma 走查的**临时探针文件**，快速导航到目标页面并截图。

> **核心原则**：探针是**一次性临时文件**，目标是「探索到达」而非「写稳定脚本」。
> 允许裸 sleep、写死坐标、简化定位策略。**但必须使用 `exec_step_with_observ` 单步调试模式逐步推进**。

---

## 探针文件规范

### 文件位置

```
outputs/figma_probe_tmpfile/<workflow-id>/tmp_probe.py
```

- **不提交 git**（已在 `.gitignore` 中排除）
- **不做 lint 检查**
- **不追求稳定性/可维护性**

### 文件结构模板

```python
"""
Figma 走查临时探针 — <wf-id> / <page_id>

⚠️ 临时文件，不做 lint，不提交 git
目标：快速到达目标页面并截图，不追求稳定性
"""
import os
import time
import logging

from outputs.vigil_toolbox import schema_jump

logger = logging.getLogger(__name__)


PROBE_META = {
    "workflow_id": "<wf-id>",
    "page_id": "<node_id>",
    "page_desc": "<页面描述>",
    "save_dir": "/tmp/<wf-id>-shots",
}


def _probe_navigate(ctx):
    """快速导航到目标页面.
    
    基于 Pre-Step 感知产物编写，目标是「到达」而非「稳定」.
    
    允许:
      - 裸 sleep (time.sleep(N))
      - 写死坐标 (ctx.tap(x, y))
      - 简化定位策略 (仅用 text/ocr)
      - schema 直跳 (最快)
    
    不允许:
      - 复杂的等待策略 (wait_until)
      - 多层 fallback 定位
      - 断言验证 (非测试目的)
    """
    # 方式 1: schema 直跳（最快，推荐）
    # 参考 knowledge/app_schema/mapapp协议.md 和 schema_jump.py
    schema_jump.home(ctx)  # 示例：跳转到首页
    
    # 方式 2: 如果需要多步操作（基于 Pre-Step 感知）
    # screen = ctx.capture()
    # btn = find.xml(desc=r"热状态").resolve(screen)
    # if btn:
    #     ctx.tap(btn, name="tap_hot_status")
    #     time.sleep(1)


def _probe_snapshot(ctx):
    """截图保存到本地."""
    save_dir = PROBE_META["save_dir"]
    os.makedirs(save_dir, exist_ok=True)

    page_id_safe = PROBE_META["page_id"].replace(":", "_")
    save_path = os.path.join(save_dir, f"{page_id_safe}_actual.png")

    try:
        # 方式 1: snapshot_and_save（优先，框架原生支持）
        ctx.snapshot_and_save(path=save_path)
        logger.info(f"截图已保存: {save_path}")
    except (AttributeError, TypeError):
        # 方式 2: capture + image_bytes（退化兼容）
        screen = ctx.capture()
        with open(save_path, "wb") as f:
            f.write(screen.image_bytes)
        logger.info(f"截图已保存（退化模式）: {save_path}")

    return save_path


def run(ctx):
    """探针主流程."""
    try:
        _probe_navigate(ctx)
        time.sleep(2)  # 等待页面稳定（探针允许裸 sleep）
        _probe_snapshot(ctx)
    finally:
        pass  # 探针不做现场清理
```

---

## 【核心】exec_step_with_observ 单步调试模式

> **核心改进**：**禁止**一次性 `run_case.py` 执行完整探针。
> 必须使用 `exec_step_with_observ` **逐步单步调试**，每步都观察结果后再决定下一步。

### 为什么需要单步调试？

| 对比项 | 一次性 run_case | 单步调试 |
|--------|----------------|---------|
| 执行方式 | 整个 run() 函数一次执行 | 逐个函数单独调用 |
| 失败排查 | 只能看最终结果和日志 | 每步都有 OCR/XML/截图反馈 |
| 调试效率 | 低（需反复修改重跑）| 高（即时看到每步效果）|
| 适用场景 | 已验证稳定的 case.py | **临时探针（首次探索）**|

### 单步调试循环流程

```
┌─────────────────────────────────────────────┐
│  for step_i in navigation_steps:             │
│                                             │
│    ① 基于 Pre-Step 感知产物决策              │
│       locator 策略 / action 类型             │
│       （参考 §3.0 的感知产物）               │
│                                             │
│    ② 写/修改 tmp_probe.py 中的函数           │
│       _stepN_xxx(ctx)                       │
│                                             │
│    ③ exec_step_with_observ                  │
│       --call _step_i                        │
│       （MCP 单步调用）                       │
│                                             │
│    ④ 观察返回结果                           │
│       ├─ PAGE STATE（OCR/XML/截图）         │
│       ├─ 是否到达预期中间态                  │
│       └─ 关键控件是否可见                    │
│                                             │
│    ⑤ 决策                                   │
│       ├─ 通过 → 继续 step i+1               │
│       └─ 失败 → 排查 → 修正 → 重试          │
│              （最多 2 轮/步）                │
│                                             │
└─────────────────────────────────────────────┘

到达目标页后：
    ⑥ 调用 _probe_snapshot(ctx) 截图保存
```

### MCP 工具调用示例

#### Step 1: 导航到目标页面

```json
{
  "serverName": "vigil-device-bridge",
  "toolName": "exec_step_with_observ",
  "arguments": "{\"case_path\": \"outputs/figma_probe_tmpfile/wf-e16172a1/tmp_probe.py\", \"call\": \"_probe_navigate\", \"kind\": \"adb\", \"device_id\": \"3DK0225528047952\"}"
}
```

#### Step 2: 截图保存

```json
{
  "serverName": "vigil-device-bridge",
  "toolName": "exec_step_with_observ",
  "arguments": "{\"case_path\": \"outputs/figma_probe_tmpfile/wf-e16172a1/tmp_probe.py\", \"call\": \"_probe_snapshot\", \"kind\": \"adb\", \"device_id\": \"3DK0225528047952\"}"
}
```

### 返回值解读

`exec_step_with_observ` 返回包含以下信息：

```json
{
  "status": "success",
  "step_name": "_probe_navigate",
  "duration_ms": 1234,
  "evidence": {
    "screenshot_path": "/path/to/screenshot.png",
    "ocr_text": "首页\n搜索地点、公交、地铁\n驾车\n问一问...",
    "xml_snippet": "...",
    "element_found": true,
    "element_info": {
      "bounds": [100, 200, 300, 400],
      "text": "热状态"
    }
  },
  "page_state": {
    "current_page": "MapHomePage",
    "visible_elements": ["搜索栏", "Tab栏", "地图区域"],
    "unexpected_popups": []
  }
}
```

**关键字段**：

| 字段 | 说明 | 用途 |
|------|------|------|
| `status` | `"success"` 或 `"failure"` | 判断步骤是否成功 |
| `evidence.screenshot_path` | 该步骤执行后的截图路径 | 用于视觉确认 |
| `evidence.ocr_text` | 当前页面 OCR 识别文字 | 判断是否到达正确页面 |
| `evidence.element_found` | 目标元素是否找到 | 验证关键控件可达性 |
| `page_state.current_page` | 推断的当前页面 ID | 确认导航是否生效 |

---

## 探索失败时的处理策略

### 止损规则

| 条件 | 操作 | 原因 |
|------|------|------|
| 同一步骤连续失败 2 次 | 标注 skip，继续下一张图片 | 避免无限重试 |
| 单张图片总耗时 > 5 分钟 | 标注 skip，继续下一张图片 | 控制整体走查时间 |
| 设备连接断开 | 记录进度，重新连接后从断点继续 | 设备不稳定时常见 |
| 页面无法到达（如需要特殊数据）| 标注「需手动准备」，在报告中说明 | 不是所有状态都能自动触发 |

### 常见失败原因及解决方案

| 失败现象 | 可能原因 | 解决方案 |
|---------|----------|----------|
| OCR 显示桌面而非 App | App 未启动或崩溃 | 先 `terminate_and_launch_app` 冷启动 |
| OCR 显示上一页面 | 跳转未生效 | 增加 sleep 时间或检查 schema 参数 |
| 目标元素不在 XML 中 | 元素尚未渲染或被遮挡 | 增加等待时间或先关闭弹窗 |
| 点击位置偏移 | 坐标系或分辨率问题 | 使用 find.xml/text 替代坐标点击 |
| 弹窗遮挡操作 | 有未预期的弹窗出现 | 先关闭弹窗再操作 |

### 排查工具链

```text
失败发生
   ↓
① 读 ERROR 内容 + traceback（stdout 输出）
   ↓
② 读 PAGE STATE：
   - screenshot_path → 查看截图
   - ocr_text → 分析当前页面文字
   - xml_snippet → 查找节点是否存在
   ↓
③ 对比 Pre-Step 感知产物：
   - 当前页面是否符合预期？
   - 目标元素是否在感知列表中？
   - 是否有未预料的 pitfall？
   ↓
④ 修正方案：
   - 升级定位策略（L1→L2→L3）
   - 增加等待时间
   - 补充前置操作（关闭弹窗等）
   ↓
⑤ 重试（最多 2 轮）
```

---

## 组件类图片的探针编写

### 核心原则

**组件不单独生成探针文件**，而是在其所属父页面的探针中追加组件截图函数。

### 编写模式

```python
# 在同一个 tmp_probe.py 中，页面探针之后追加组件探针

def _probe_component_<node_id>_<desc>(ctx):
    """截取「<组件描述>」组件.

    所属页面: <父页面 PageId>
    目标状态: <具体状态描述>
    数据准备: <是否需要额外数据，如何触发>
    """
    import time
    
    # 如果需要额外操作才能看到组件
    # screen = ctx.capture()
    # expand_btn = find.xml(desc=r"展开").resolve(screen)
    # if expand_btn:
    #     ctx.tap(expand_btn, name="expand_something")
    #     time.sleep(1)
    
    time.sleep(0.5)  # 等待渲染
    save_path = os.path.join(PROBE_META["save_dir"], "<node_id>_actual.png")
    try:
        ctx.snapshot_and_save(path=save_path)
    except (AttributeError, TypeError):
        screen = ctx.capture()
        with open(save_path, "wb") as f:
            f.write(screen.image_bytes)


def run(ctx):
    """探针主流程：先页面截图，再逐个组件截图."""
    try:
        _probe_navigate(ctx)                      # 导航到父页面
        time.sleep(2)
        _probe_snapshot(ctx)                      # 父页面整体截图
        
        # 组件截图（按需追加）
        _probe_component_3979_20292_typhoon(ctx)  # 组件 1
        # _probe_component_xxx_yyy(ctx)           # 组件 2
        # ...
        
    finally:
        pass  # 探针不做现场清理
```

### 组件触发的常见场景

| 场景 | 触发方法 | 示例代码 |
|------|---------|---------|
| 展开折叠列表 | 点击展开按钮 | `ctx.tap(find.xml(desc=r"展开").resolve(screen))` |
| 选中某个 Tab | 点击 Tab 项 | `ctx.tap(find.xml(text=r"驾车").resolve(screen))` |
| 触发弹窗 | 点击入口按钮 | `ctx.tap(find.xml(desc=r"出行偏好").resolve(screen))` |
| 数据注入后刷新 | 注入数据 + 下拉刷新 | `data_inject(...)` + `swipe_down()` |
| 特定状态切换 | 切换开关/选项 | `ctx.tap(find.xml(desc=r"开关").resolve(screen))` |

---

## snapshot_and_save 用法详解

### 方法签名

```python
def snapshot_and_save(self, path: str, **kwargs) -> None:
    """截取当前屏幕并保存到指定路径.
    
    Args:
        path: 保存路径（绝对路径，建议 .png 后缀）
        **kwargs: 其他参数（传递给底层 capture 实现）
    """
```

### 使用优先级

| 优先级 | 方法 | 适用条件 |
|--------|------|----------|
| **1（首选）** | `ctx.snapshot_and_save(path=save_path)` | 框架原生支持，最稳定 |
| **2（退化）** | `screen.capture()` + `screen.image_bytes` → `open().write()` | snapshot_and_save 不可用时 |

### 退化兼容写法

```python
def _probe_snapshot(ctx):
    """截图保存到本地（带退化兼容）."""
    save_path = "/tmp/wf-e16172a1-shots/3965_3352_actual.png"
    
    try:
        # 方式 1: 框架原生方法（首选）
        ctx.snapshot_and_save(path=save_path)
        logger.info(f"截图已保存: {save_path}")
    except (AttributeError, TypeError) as e:
        # 方式 2: 退化兼容（当 snapshot_and_save 不可用时）
        logger.warning(f"snapshot_and_save 不可用 ({e})，使用退化模式")
        screen = ctx.capture()
        with open(save_path, "wb") as f:
            f.write(screen.image_bytes)
        logger.info(f"截图已保存（退化模式）: {save_path}")
    
    return save_path
```

---

## 探针骨架生成脚本

### 使用方法

```bash
PYTHONPATH=. .venv/bin/python \
  .workbuddy/skills/vigil-script-debugging/scripts/generate_probe_tmpfile.py \
  --workflow-id wf-e16172a1 \
  --page-id "3965:3352" \
  --page-desc "首页默认态" \
  --schema "mapapp://map/maphome" \
  --out outputs/figma_probe_tmpfile/wf-e16172a1/
```

### 参数说明

| 参数 | 必选 | 说明 |
|------|------|------|
| `--workflow-id` | ✅ | workflow ID |
| `--page-id` | ✅ | Figma 节点 ID（用于命名和配对）|
| `--page-desc` | ✅ | 页面描述（写入注释和元数据）|
| `--schema` | ✅ | 目标页面的 schema URI（用于导航）|
| `--out` | ✅ | 输出目录（默认 `outputs/figma_probe_tmpfile/<wf-id>/`）|
| `--save-dir` | ❌ | 截图保存目录（默认 `/tmp/<wf-id>-shots`）|

### 产物

生成的探针文件包含：
- 完整的导入语句
- `PROBE_META` 元数据字典
- `_probe_navigate()` 函数骨架（含 schema 跳转占位）
- `_probe_snapshot()` 函数（含退化兼容）
- `run()` 主流程函数

**注意**：生成的骨架可能需要手动修改（特别是导航逻辑），基于 Pre-Step 感知产物填充。

---

## 与正式 case.py 的区别

| 维度 | 临时探针（本 skill） | 正式 case.py（vigil-script-authoring）|
|------|---------------------|-------------------------------------|
| **目标** | 快速到达目标页面并截图 | 稳定可重复执行的测试用例 |
| **文件位置** | `figma_probe_tmpfile/`（临时）| `test_cases/<domain>/`（正式）|
| **Lint 检查** | 不做 | 必须 |
| **稳定性要求** | 低（允许失败重试）| 高（必须稳定通过）|
| **等待策略** | 允许裸 sleep | 必须使用 wait_until/显式等待 |
| **定位策略** | 允许简化（仅 text/ocr）| 必须完整（XML + text + OCR fallback）|
| **错误处理** | 简单 try-except | 完整的异常处理和日志 |
| **现场清理** | 不做（pass）| 必须（teardown）|
| **执行方式** | **exec_step_with_observ 单步调试** | run_case.py 全量执行 |
| **Git 提交** | 不提交 | 必须提交 |

---

*最后更新：2026-08-25*
