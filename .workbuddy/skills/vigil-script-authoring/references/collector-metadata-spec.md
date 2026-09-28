# collector-metadata-spec.md

> **采集器元数据规范**：所有截图采集器必须遵循的二维度数据有效性校验标准。
> **适用范围**：`outputs/scripts/*/collectors/` 下的所有采集器用例。

---

## 📋 规范背景

### 问题场景
UI 自动化用例依赖历史截图数据进行模板匹配验证，但以下情况会导致数据失效：
- ⏰ **时间过期**：截图采集时间超过 TTL（默认3小时）
- 🔄 **App更新**：被测应用重装或版本更新（UI布局、元素ID变化）

### 解决方案
通过**二维度校验机制**确保数据复用的安全性和准确性。

---

## 🔧 二维度校验机制

### 维度定义

| 维度 | 校验字段 | 检查逻辑 | 失败后果 |
|------|---------|---------|---------|
| **维度1** | `collected_at` (采集时间) | 数据年龄 < TTL (默认3小时) | ❌ 自动触发重新采集 |
| **维度2** | `app_lastUpdateTime` (App安装时间) | manifest中的安装时间 == 当前App安装时间 | ❌ 自动触发重新采集 |

### 校验流程图

```
用例执行 Step0: ensure_collection_fresh()
    │
    ├── 读取最新 manifest.json
    │   ├── 缺少 manifest? ──→ ✅ 直接采集
    │   └── 存在 manifest? ──→ 继续二维度检查
    │
    ├── [维度1] 时间检查
    │   ├── collected_at < TTL (3h)? ──→ ✅ 通过
    │   └── collected_at >= TTL? ──→ ❌ 过期, 触发采集
    │
    └── [维度2] App版本一致性检查 (严格模式)
        ├── manifest.app_lastUpdateTime 为空/缺失? ──→ ❌ 元数据不完整, 触发采集
        ├── 无法获取当前 App 版本? ──→ ⚠️ 跳过此维度(ADB不可用等)
        └── lastUpdateTime 匹配? ──→ ✅ 通过 / ❌ 不匹配(可能重装/更新), 触发采集
    │
    └── 所有通过的维度? ──→ ✅ 数据有效, 复用历史截图
```

> **⚠️ 严格模式说明**：维度2采用"缺失即失效"原则。如果 manifest 中缺少 `app_lastUpdateTime` 字段，系统会判定为**元数据不完整**并强制重新采集，以确保后续校验有据可依。

---

## 📝 采集器开发规范

### 必须遵守的规则

#### ✅ 规则1：使用 `run_screenshot_collection()` 辅助函数（推荐）

```python
from _nav_common.screenshot_session import run_screenshot_collection

def step(ctx):
    route = load_route("route_001_guide_panel")

    # ✅ 推荐: 使用辅助函数, 会自动处理元数据采集和保存
    session = run_screenshot_collection(
        ctx,
        route,
        orientation_toggle_after_seconds=0,  # 是否需要横竖屏切换
        interval_seconds=3.0,                # 截图间隔
        max_duration_seconds=120,            # 最大采集时长
        voice_enabled=True,                  # 是否采集语音日志
    )
    # manifest 已自动保存, 包含:
    # - app_lastUpdateTime (自动通过 ADB shell dumpsys package 获取)
```

#### ✅ 规则2：手动管理 ScreenshotSession 时需显式传入 ctx

```python
from _nav_common.screenshot_session import ScreenshotSession

def step(ctx):
    route = load_route("route_001_guide_panel")
    output_dir = get_latest_screenshots_dir(route["id"])

    session = ScreenshotSession(
        route_id=route["id"],
        output_dir=output_dir,
        interval_seconds=3.0,
        voice_enabled=True,
    )

    # ... 执行导航和截图操作 ...

    # ✅ 正确: save_manifest() 会自动探测 app_lastUpdateTime
    # (通过 session._ctx 获取设备信息)
    session.save_manifest()
```

#### ✅ 规则3：多次调用 save_manifest 时保留已有元数据

如果需要在采集完成后追加截图（如小结页）并重新保存 manifest：

```python
# 首次保存 (在 run_screenshot_collection 内部完成, 已包含完整元数据)
session = run_screenshot_collection(ctx, route)

# 追加额外截图
_capture_summary_page(ctx, session)

# ✅ 正确: 再次调用 save_manifest, 会保留已有的 app_lastUpdateTime
session.save_manifest()
```

### ❌ 禁止的做法

#### ❌ 错误示例1：未设置 session._ctx

```python
# ❌ 错误: 未设置 _ctx, 导致无法自动获取 app_lastUpdateTime
session = ScreenshotSession(
    route_id=route["id"],
    output_dir=output_dir,
)
# 缺少: session._ctx = ctx
session.save_manifest()  # manifest 中 app_lastUpdateTime 将为 None
```

#### ❌ 错误示例2：手动覆盖 extra_meta 清空元数据

```python
# ❌ 错误: extra_meta 显式传入空值, 覆盖了自动探测的值
session.save_manifest(extra_meta={"app_lastUpdateTime": None})
```

---

## 📊 manifest.json 标准格式

### 完整字段清单

```json
{
  "route_id": "route_001_guide_panel",
  "collected_at": "2026-07-22T12:30:0.000000",
  "total_screenshots": 12,
  "total_elapsed_seconds": 35.5,
  "interval_seconds": 3.0,
  "output_dir": "/path/to/screenshots/route_001_guide_panel/20260722-123045",

  "=== 二维度校验字段 (必须非空) ===": "",
  "device_id": "127.0.0.1:55200",
  "app_lastUpdateTime": "2026-07-22 00:46:23",

  "=== 截图列表 ===": "",
  "screenshots": [
    {
      "idx": 0,
      "png": "0000_20260722-123100.png",
      "elapsed": 1.23,
      "ocr_len": 150,
      "ocr_text": "...",
      "tag": null
    }
  ],

  "=== 语音日志 (可选) ===": "",
  "voice_logs": [...],
  "total_voice_entries": 10,
  "total_raw_frames": 25
}
```

### 字段必填性说明

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `route_id` | string | ✅ | 路线ID |
| `collected_at` | string (ISO8601) | ✅ | 采集完成时间戳 |
| `device_id` | string | ⚪ 可选 | 设备序列号 (记录用途, 不参与校验) |
| `app_lastUpdateTime` | string | ✅ **[关键]** | App安装/更新时间 (用于维度2校验) |
| `screenshots` | array | ✅ | 截图元数据列表 |
| `voice_logs` | array | ❌ | 语音识别结果 (可选) |

---

## 🛠️ 工具函数参考

### 数据新鲜度检查函数

位置：`outputs/scripts/_nav_common/data_freshness.py`

```python
def ensure_collection_fresh(ctx, route_id, collector_case_dir,
                           ttl_seconds=10800, module_name="bike_nav"):
    """
    确保截图数据新鲜度 (二维度校验: 时间 + App版本).

    Args:
        ctx: 用例上下文
        route_id: 路线ID (如 "route_001_guide_panel")
        collector_case_dir: 采集器目录路径
        ttl_seconds: 数据有效期 (秒), 默认3小时 (10800s)
        module_name: 模块名称 (用于日志)

    Returns:
        dict: freshness 结果 (含 fresh/auto_collected 等字段)

    行为:
        1. 检查 manifest.json 的两个维度:
           - 维度1: 时间检查 (collected_at < TTL)
           - 维度2: App版本检查 (app_lastUpdateTime 一致)
        2. 所有维度通过 → 返回 fresh=True, 复用历史截图
        3. 任一维度失败 → 自动调用采集器 → 返回 fresh=True, 新数据已就绪
    """
```

---

## 🧪 测试验证清单

### 新采集器上线前的检查项

- [ ] **代码审查**
  - [ ] 是否使用了 `run_screenshot_collection()` 辅助函数？
  - [ ] 是否避免了手动清空 `app_lastUpdateTime`？
  - [ ] 多次 `save_manifest()` 调用时是否保留了元数据？

- [ ] **本地测试**
  ```bash
  # 执行采集器
  PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-script-authoring/scripts/run_case.py \
      outputs/scripts/bike_nav/collectors/collect_route_001_guide_panel/case.py \
      --driver adb --device-id <device_id> --runs 1

  # 检查生成的 manifest.json
  cat outputs/scripts/bike_nav/screenshots/route_001_guide_panel/<latest>/manifest.json
  # 确认 app_lastUpdateTime 字段非空
  ```

- [ ] **时效性验证**
  ```bash
  # 立即执行依赖该数据的用例 (应该跳过采集, 复用刚采集的数据)
  PYTHONPATH=. .venv/bin/python scripts/run_case.py \
      outputs/scripts/bike_nav/case_bike_nav_traffic_light/case.py \
      --driver adb --device-id <device_id> --runs 1

  # 检查日志输出, 应包含:
  # "[Freshness] ✅ 数据有效, 跳过采集"
  ```

- [ ] **App版本变更测试** (可选)
  ```bash
  # 重装/更新被测应用后执行同一用例 (应该触发重新采集)
  # 检查日志输出, 应包含:
  # "[Freshness] ❌ App版本已变化(manifest=xxx, current=yyy) → 需要重新采集"
  ```

---

## 🐛 常见问题排查

### Q1: manifest 中 app_lastUpdateTime 为 null？

**原因排查顺序：**
1. 采集器是否设置了 `session._ctx = ctx`？
2. `ctx.driver.device_id` 是否可访问？（检查 ADB 连接状态）
3. ADB shell 命令是否可执行？（检查设备权限）

**修复方法：**
```python
# 确保设置 _ctx
session._ctx = ctx
```

### Q2: 校验总是触发重新采集，即使数据看起来有效？

**可能原因：**
1. **严格模式生效**：manifest 中缺少 `app_lastUpdateTime` → 系统判定为"元数据不完整"
2. **时间格式问题**：`collected_at` 不是 ISO8601 格式
3. **App版本不一致**：App被重装或更新过

**调试方法：**
```python
# 在用例中添加调试日志
from _nav_common.data_freshness import check_data_freshness

result = check_data_freshness(route_id, ttl_seconds=10800)
import json
print(json.dumps(result, indent=2, ensure_ascii=False))
```

### Q3: 如何调整数据有效期？

**修改 TTL 参数：**

```python
# 方法1: 在 ensure_collection_fresh() 调用时指定
ensure_collection_fresh(ctx, route_id, collector_case_dir, ttl_seconds=7200)  # 2小时

# 方法2: 修改全局默认值 (data_freshness.py 第28行)
DEFAULT_DATA_TTL_SECONDS = 6 * 60 * 60  # 改为6小时
```

---

## 📚 相关文档索引

| 文档 | 说明 |
|------|------|
| `data-injection-guide.md` | 数据注入指南（POI坐标、地点查询） |
| `toolbox-api-guide.md` | Phase 2 API工具箱指南 |
| `screenshot_session.py` | 截图会话管理源码 |
| `data_freshness.py` | 数据新鲜度校验源码 |
| `orientation_helper.py` | 设备信息获取工具函数 |

---

## 📝 版本历史

| 版本 | 日期 | 作者 | 变更内容 |
|------|------|------|---------|
| v1.0 | 2026-07-22 | AI Assistant | 初始版本，定义三维度校验规范 |
| v2.0 | 2026-07-22 | AI Assistant | 精简为二维度校验（移除设备维度），TTL调整为3小时 |

---

> **维护说明**：本文档属于 Skill 规范的一部分，新增采集器时**必须**参照本规范进行开发和验收。
