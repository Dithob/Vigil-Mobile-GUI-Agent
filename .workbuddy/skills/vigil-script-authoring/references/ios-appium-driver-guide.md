# iOS Appium 驱动指南（iOS Appium Driver Guide）

> 首期落地基线，后续随真机经验持续完善。

## 1. Appium + XCUITest 驱动

```python
from outputs.vigil_core.device import create_driver

driver = create_driver(
    kind="appium",
    platform="ios",
    device_id="<UDID>",
    app_id="com.tencent.sosomap.dailybuild",
    appium_server_url="http://127.0.0.1:4723",
    wda_url="http://127.0.0.1:8100",
    platform_version="26.4.2",
    device_name="iPhone 14",
)
driver.connect()
```

## 2. WDA 前置条件

- WebDriverAgent 已在设备上签名安装或使用预构建版本。
- 推荐使用 `scripts/ios_poc/wda_watchdog.py ensure --udid <UDID>` 进行保活。
- Appium Session 建立时传入 `webDriverAgentUrl` 即可复用已有 WDA。

## 3. 设备发现

```bash
PYTHONPATH=. .venv/bin/python -m outputs.tools.debug_cli.session list
```

返回 iOS 设备字段包含 `device_id`（UDID）、`name`、`model`、`os_version`、`connection`。

## 4. 调试入口

```bash
# 单步感知（复用同一 Broker/Appium Session）
PYTHONPATH=. .venv/bin/python -m outputs.tools.debug_cli.snap --kind appium --platform ios --device-id <UDID>
PYTHONPATH=. .venv/bin/python -m outputs.tools.debug_cli.screenshot_with_element --kind appium --platform ios --device-id <UDID>
PYTHONPATH=. .venv/bin/python -m outputs.tools.debug_cli.find --kind appium --platform ios --device-id <UDID> --xml-desc '^公交地铁$'
PYTHONPATH=. .venv/bin/python -m outputs.tools.debug_cli.exec_step_with_observ --kind appium --platform ios --device-id <UDID> --script "<代码>"
```

## 5. 用例执行

```bash
PYTHONPATH=. .venv/bin/python .workbuddy/skills/vigil-script-authoring/scripts/run_case.py \
  path/to/case_ios.py \
  --platform ios --driver appium \
  --device-id <UDID> --app-id com.tencent.sosomap.dailybuild \
  --appium-url http://127.0.0.1:4723 --wda-url http://127.0.0.1:8100 \
  --platform-version 26.4.2 --device-name 'iPhone 14' \
  --runs 1 --no-db-sync --no-cos-backup
```

## 6. 定位策略

| 层级 | iOS 实现 |
|---|---|
| L1 | XCUITest accessibility `label` / `identifier`，用 `find.xml(desc=...)` |
| L2 | OCR 文本（跨平台通用） |
| L3 | 模板匹配（资产隔离到 `assets/ios/`） |
| L4 | 自定义筛选/排序 |
| L5 | 截图像素坐标（需注释并 lint 允许） |

iOS 定位首选 `label` 和 `identifier`。若控件无稳定 identifier，应推动研发补充 accessibility identifier。
