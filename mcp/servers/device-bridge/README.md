# vigil-device-bridge

设备控制 MCP Server。让 Agent 能在 Android 真机/模拟器上执行操作。

> 状态：**占位**，`server.py` 待实现。

## 规划的工具签名

| Tool | 入参 | 出参 | 用途 |
| --- | --- | --- | --- |
| `connect` | `serial?` | `{connected, device_info}` | 连接设备，缺省选取唯一在线设备 |
| `list_devices` | — | `[{serial, model, android_version, online}]` | 列出可用设备 |
| `launch_app` | `package, activity?` | `{pid}` | 冷启动被测 App |
| `stop_app` | `package` | `{ok}` | 强制停止 |
| `click` | `selector, by?` | `{ok, elapsed}` | 点击控件（按 `resourceId>text>contentDesc>xpath` 优先级） |
| `input_text` | `selector, text` | `{ok}` | 输入文本 |
| `swipe` | `direction, duration_ms?` | `{ok}` | 滑动 |
| `press_key` | `key: back\|home\|enter` | `{ok}` | 按键 |
| `reproduce_case` | `case_json` | `{steps:[{step, ok, elapsed}]}` | 按用例 JSON 逐步执行并返回轨迹 |

## 启动

```bash
python mcp/servers/device-bridge/server.py
```

依赖：`uiautomator2`、`adbutils`（已在本项目 `pyproject.toml` 中）。

## 待定事项

- 失败重试策略：单击失败是否自动重试？（建议：只在等待超时时重试，定位失败不重试，直接报错）
- 是否暴露原始 adb 命令执行口 —— 有安全风险，倾向**不暴露**，只暴露语义化工具
