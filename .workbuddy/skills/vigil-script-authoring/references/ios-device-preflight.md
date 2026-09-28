# iOS 设备 preflight 检查

## 快速检查

```bash
PYTHONPATH=. .venv/bin/python -m outputs.tools.debug_cli.session list
```

若 iOS 设备未出现，按以下顺序检查。

## 环境依赖

1. **macOS + Xcode**：需安装 Xcode 并至少启动过一次。
2. **idb / pymobiledevice3**：`pymobiledevice3` 已在项目 .venv 中，可执行。

## USB 连接

1. USB 线直连 Mac。
2. 在 iPhone 上：设置 → 隐私与安全性 → 开发者模式 → 打开。
3. iPhone 解锁后首次连接时会弹出"信任此电脑？"，点击**信任**。

## WDA 状态

```bash
curl -s http://127.0.0.1:8100/status | python -m json.tool
```

若返回 `"ready": true` 则 WDA 健康。

若不可达，使用 watchdog 保活：

```bash
PYTHONPATH=. .venv/bin/python scripts/ios_poc/wda_watchdog.py ensure --udid <UDID>
```

## Appium Server 状态

```bash
curl -s http://127.0.0.1:4723/status | python -m json.tool
```

## 常见问题

| 现象 | 原因 | 修复 |
|---|---|---|
| `idb list` 或 `pymobiledevice3` 无设备 | USB 未连接 / 未信任 / 开发者模式未开 | 按 USB 连接步骤检查 |
| WDA timeout | 设备锁屏 / WDA 僵死 | watchdog ensure 重建 |
| Appium session 超时 | `wdaLaunchTimeout` 不足 | 提升到 120 秒 |
| 截图黑屏 | 设备在锁屏状态或 App 在后台 | 解锁设备并激活 App |
