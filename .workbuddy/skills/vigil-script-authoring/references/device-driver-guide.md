# 设备驱动指南（Device Driver Guide）

> 本文档说明 `outputs.vigil_core.device` 工厂的使用方式：**任何 case 调试或多次执行都必须通过 `acquire_device()` 获取设备**，不允许凭空想象屏幕状态写 case。

---

## 1. 工厂总览

```python
from outputs.vigil_core.device import acquire_device, create_driver, DeviceAcquisitionError
```

| 入口 | 用途 | 失败行为 |
|------|------|---------|
| `acquire_device(prefer=[...], ...)` | **SKILL 推荐入口**：按优先级降级取设备 | 全部失败抛 `DeviceAcquisitionError`，要求停止流程 |
| `create_driver(kind, ...)` | 显式指定单一驱动类型；轻量构造，不自动 connect | 立即抛 ValueError |

---

## 2. 三类 MCP 设备 + ADB 兜底

| 类型 | 适用场景 | 关键限制 | 接入要求 |
|------|---------|---------|----------|
| `smart_run` | 公司内远程真机/云模拟器，最贴近线上 | 需 `assign_device` 占用 session，时长 30min 自动续期 | 注入 `mcp_call`，先 `list_devices` → `assign_device` → 拿到 `device_id` |
| `mobile_mcp` | 本地或开发机连接的真机/模拟器，IDE 会话内可视化调试 | 仅支持本地或局域网内设备 | 注入 `mcp_call`，`mobile_list_available_devices` 后选定 |
| `adb` | CI / 批跑 / 本地无 MCP 时的兜底 | 中文输入只支持基础 ASCII，复杂 IME 需要旁路 | 系统 `adb` 在 PATH 中，设备 USB 连接或 emulator 启动 |
| `dummy` | 单测 / lint 干跑 | 不连接真实设备，所有动作 no-op | 无 |

### 推荐使用策略

| 阶段 | 推荐顺序 | 原因 |
|------|---------|------|
| **SKILL 调试期**（Phase 0 + Phase 1 explore-write-verify 循环） | `smart_run > mobile_mcp > adb` | LLM 在 IDE 会话内可直接看到设备实况，smart_run 还能在 Web 端共享屏幕 |
| **run_case.py 多次执行**（Phase 2） | `adb > smart_run` | adb 稳定无依赖网络；smart_run 适合无本机设备场景 |
| **CI** | `adb` 唯一选择 | 不依赖 MCP runtime |

---

## 3. acquire_device 调用示例

### 3.1 自动降级（默认）

```python
from outputs.vigil_core.device import acquire_device

# 调试期: 自动按 smart_run > mobile_mcp > adb 顺序尝试
driver = acquire_device(
    prefer=["smart_run", "mobile_mcp", "adb"],
    mcp_call=mcp_call,        # CodeBuddy 注入；缺省时 smart_run / mobile_mcp 自动跳过
    device_id=device_id,      # 显式指定时直连; 省略时 smart_run 会自动 assign
)
```

### 3.2 显式指定

```python
# 强制 smart_run, 自动 assign 一台 Xiaomi 设备
driver = acquire_device(kind="smart_run", mcp_call=mcp_call)

# 强制 mobile_mcp + 已知 device_id
driver = acquire_device(kind="mobile_mcp", mcp_call=mcp_call, device_id="cej7tsv...")

# 强制 adb + 模拟器
driver = acquire_device(kind="adb", device_id="emulator-5554")

# CI 场景: 不依赖 MCP
driver = acquire_device(prefer=["adb"])
```

### 3.3 失败诊断

```python
from outputs.vigil_core.device import acquire_device, DeviceAcquisitionError

try:
    driver = acquire_device(prefer=["smart_run", "mobile_mcp", "adb"], mcp_call=None)
except DeviceAcquisitionError as e:
    # 每一种候选的失败原因都在 e.attempts 里
    for kind, err in e.attempts:
        print(f"  {kind}: {err}")
    raise  # SKILL 要求: 取不到设备必须停止, 不允许凭空写 case
```

---

## 4. SmartRun MCP 接入要点

SmartRun 工具命名与 mobile-mcp 不一致（参见 `refer_code/device/smartrun_client.py`）：

| 操作 | 工具名 | 关键参数 |
|------|--------|---------|
| 列出可用设备 | `list_devices` | `platform=android` |
| 分配设备（独占） | `assign_device` | `platform / device_id? / duration / auto_renew` |
| 续期 | `renew_device` | `device_id / duration` |
| 释放 | `release_device` | `device_id` |
| 截图 | `screenshot` | `device_id` (返回**图片 URL**，需下载) |
| dump UI | `shell` + `uiautomator dump` | 推荐用法；smart-run 也提供 `dump_ui_hierarchy` |
| 点击 | `tap` | `device_id / x / y` (像素坐标) |
| 输入 | `input_text` | `device_id / text` |
| 启动 App | `launch_app` | `device_id / package_name` |
| URL Scheme | `open_url` | `device_id / url` |
| Shell | `shell` | `device_id / command / timeout` |

`SmartRunDriver` 已封装上述差异，调用方只需注入 `mcp_call`：

```python
from outputs.vigil_core.device import SmartRunDriver

# 方式 A: 已有 device_id (推荐, 由调用方控制设备生命周期)
driver = SmartRunDriver(device_id="...", mcp_call=mcp_call)
driver.connect()

# 方式 B: 让 driver 自动 assign
driver = SmartRunDriver.assign(mcp_call=mcp_call, brand="Xiaomi")
driver.connect()
# 注意: 用完一定要 driver.close(), 会自动 release_device
```

### 关键注意

1. **session 时长**：默认 30 分钟，超时设备被回收。SKILL 调试期会话可能超过 30min，请确保 `auto_renew=True`（默认开启）。
2. **截图较慢**：smart-run 截图先上传 COS 再回 URL，再下载到本地，单次约 2~5s。Phase 1 EXPLORE 频繁取截图时，建议只保留截图字节用于 LLM 上下文，**不要每次都解码渲染**。
3. **adb 命令通过 shell 透传**：`SmartRunDriver.shell(cmd)` 会调用 smart-run 的 `shell` 工具间接执行，与本地 `AdbDriver._adb` 行为略有差异（无设备前缀）。

---

## 5. Mobile-MCP 接入要点

mobile-mcp 工具命名都以 `mobile_` 前缀：

| 操作 | 工具名 |
|------|--------|
| 列出设备 | `mobile_list_available_devices` |
| 截图 | `mobile_take_screenshot` (直接返回 base64) |
| 元素列表 | `mobile_list_elements_on_screen` (用作 UI dump 替代) |
| 点击 | `mobile_click_on_screen_at_coordinates` |
| 输入 | `mobile_type_keys` |
| 启动 App | `mobile_launch_app` |
| URL Scheme | `mobile_open_url` |

`MobileMcpDriver` 已封装，使用同上：

```python
from outputs.vigil_core.device import MobileMcpDriver
driver = MobileMcpDriver(device_id="...", mcp_call=mcp_call)
driver.connect()
```

注意 mobile-mcp **没有原生 dump UI XML 的工具**，`get_ui_xml()` 返回的是 `mobile_list_elements_on_screen` 的文本格式，**不是标准 UIAutomator XML**。如果 case 需要精准 XML 解析，请改用 `smart_run` 或 `adb`。

---

## 6. ADB 接入要点

完全本地，无外部依赖：

```python
from outputs.vigil_core.device import AdbDriver
driver = AdbDriver(serial="emulator-5554")
driver.connect()
```

- `serial` 省略时使用 `adb get-state` 默认设备；
- `screenshot()` 走 `adb exec-out screencap -p` 拿原始 PNG；
- `get_ui_xml()` 走 `uiautomator dump /sdcard/...` + `cat`，返回标准 XML；
- 中文输入只支持 ASCII；复杂 IME 需要 Yosemite 或剪贴板辅助（参见 `refer_code/device/adb_driver.py`）。

---

## 7. 在 SKILL 工作流中的位置

```
Phase 0 ─ 拆需求 + 静态推理 + (Phase 0.6) acquire_device  ←── 本文档约束
                                          │
Phase 1 ─ for step:                       │
              EXPLORE   driver.get_ui_xml() / driver.screenshot()
              WRITE     基于 dump 写代码
              VERIFY    driver.tap(...) + 再次 dump
                                          │
Phase 2 ─ lint + run_case --runs 10        ←── run_case.py 内部也用 acquire_device
                                          │
                  driver.close() / release_device
```

**铁律**：SKILL 工作流的 Phase 0.6 取不到设备时**必须停止**，并要求用户：
- 启动模拟器 / 连接真机；
- 在 IDE 中授权对应的 MCP；
- 或显式指定 `kind="adb"` 走本地。
