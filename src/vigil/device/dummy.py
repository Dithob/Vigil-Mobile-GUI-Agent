"""无设备驱动（dummy）。

用途有二：
1. 框架自检——不连设备也能把「定位 → 动作 → 断言 → 证据包」整条链路跑一遍；
2. 单测夹具——通过 ``screens`` 按调用次序回放屏幕，让感知层与定位层可以被**确定性**验证。

它刻意支持四个注入点，对应四类必须能离线测到的行为：
- ``screens``：屏幕回放序列（截图 + UI 树成对给出）；
- ``fail_on``：让指定动作抛 ``DriverActionError``（测硬断言失败时的落盘）；
- ``xml_timeout_at``：让第 N 次 UI 树抓取返回空串（测软降级）；
- ``size``：控制默认截图的 PNG 分辨率（测分辨率解析与坐标换算）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from vigil.device.base import PRESS_KEYS, Driver, DriverActionError
from vigil.device.png import make_png

__all__ = ["DEFAULT_XML", "DummyDriver", "ScreenFixture"]

DEFAULT_XML = (
    '<hierarchy rotation="0">'
    '<node index="0" text="Dummy" resource-id="com.example.app:id/title" '
    'class="android.widget.TextView" package="com.example.app" content-desc="" '
    'bounds="[0,0][1080,200]" clickable="false" enabled="true" />'
    '<node index="1" text="开始" resource-id="com.example.app:id/start" '
    'class="android.widget.Button" package="com.example.app" content-desc="开始按钮" '
    'bounds="[80,1500][1000,1620]" clickable="true" enabled="true" />'
    "</hierarchy>"
)


@dataclass(frozen=True)
class ScreenFixture:
    """一屏的原始素材：截图字节 + UI 树字符串，都可缺省。"""

    png: bytes | None = None
    xml: str | None = None
    label: str = ""


class DummyDriver(Driver):
    """不连设备的驱动：截图按 ``size`` 生成纯色 PNG，动作全部记进 ``events``。"""

    KIND = "dummy"

    def __init__(
        self,
        *,
        screens: list[ScreenFixture] | None = None,
        fail_on: frozenset[str] | set[str] = frozenset(),
        xml_timeout_at: int = -1,
        size: tuple[int, int] = (1080, 2340),
        serial: str = "dummy-0",
    ) -> None:
        super().__init__(serial=serial)
        self.screens: list[ScreenFixture] = list(screens or [])
        self.fail_on: frozenset[str] = frozenset(fail_on)
        self.xml_timeout_at = xml_timeout_at
        self.size = size
        self.events: list[dict[str, Any]] = []
        self.warnings: list[str] = []
        self._screenshot_calls = 0
        self._xml_calls = 0
        self._default_png = make_png(size[0], size[1], (255, 255, 255))

    # ------------------------------------------------------------------ 内部

    def _record(self, action: str, **payload: Any) -> None:
        event: dict[str, Any] = {"seq": len(self.events), "action": action}
        event.update(payload)
        self.events.append(event)

    def _maybe_fail(self, action: str) -> None:
        if action in self.fail_on:
            self._record(action, failed=True)
            raise DriverActionError(f"dummy 驱动被要求在第 {len(self.events)} 次 `{action}` 失败")

    def actions(self) -> list[str]:
        """已记录的动作名序列，便于断言。"""
        return [event["action"] for event in self.events]

    def _fixture(self, index: int) -> ScreenFixture | None:
        if not self.screens:
            return None
        if index >= len(self.screens):
            self.warnings.append(
                f"screens 已回放完（共 {len(self.screens)} 屏），第 {index + 1} 次采集沿用最后一屏"
            )
            index = len(self.screens) - 1
        return self.screens[index]

    # ------------------------------------------------------------------ 生命周期

    def connect(self) -> None:
        self._record("connect", serial=self.serial)
        self._connected = True

    def disconnect(self) -> None:
        self._record("disconnect")
        self._connected = False

    # ------------------------------------------------------------------ 采集

    def screenshot(self) -> bytes:
        self._require_connected()
        self._maybe_fail("screenshot")
        fixture = self._fixture(self._screenshot_calls)
        self._screenshot_calls += 1
        self._record("screenshot", screen=fixture.label if fixture else "")
        if fixture is not None and fixture.png is not None:
            return fixture.png
        return self._default_png

    def dump_xml(self) -> str:
        self._require_connected()
        self._maybe_fail("dump_xml")
        index = self._xml_calls
        self._xml_calls += 1
        if self.xml_timeout_at >= 0 and index == self.xml_timeout_at:
            self.warnings.append(f"第 {index + 1} 次 UI 树抓取模拟超时，已软降级为空串")
            self._record("dump_xml", timed_out=True)
            return ""
        fixture = self._fixture(index)
        self._record("dump_xml", screen=fixture.label if fixture else "")
        if fixture is not None and fixture.xml is not None:
            return fixture.xml
        return DEFAULT_XML

    # ------------------------------------------------------------------ 动作

    def tap(self, x: int, y: int) -> None:
        self._require_connected()
        self._maybe_fail("tap")
        self._record("tap", x=x, y=y)

    def swipe(
        self, start_x: int, start_y: int, end_x: int, end_y: int, duration_ms: int = 300
    ) -> None:
        self._require_connected()
        self._maybe_fail("swipe")
        self._record(
            "swipe",
            start=(start_x, start_y),
            end=(end_x, end_y),
            duration_ms=duration_ms,
        )

    def input_text(self, text: str) -> None:
        self._require_connected()
        self._maybe_fail("input_text")
        self._record("input_text", text=text)

    def press_key(self, key: str) -> None:
        self._require_connected()
        if key not in PRESS_KEYS:
            raise ValueError(f"未知按键 {key!r}，可选：{', '.join(PRESS_KEYS)}")
        self._maybe_fail("press_key")
        self._record("press_key", key=key)

    def long_press(self, x: int, y: int, duration_ms: int = 600) -> None:
        self._require_connected()
        self._maybe_fail("long_press")
        self._record("long_press", x=x, y=y, duration_ms=duration_ms)

    def app_start(self, package: str, activity: str | None = None) -> None:
        self._require_connected()
        self._maybe_fail("app_start")
        self._record("app_start", package=package, activity=activity)

    def app_stop(self, package: str) -> None:
        self._require_connected()
        self._maybe_fail("app_stop")
        self._record("app_stop", package=package)

    def open_schema(self, url: str) -> None:
        self._require_connected()
        self._maybe_fail("open_schema")
        self._record("open_schema", url=url)

    def current_app(self) -> tuple[str, str]:
        self._require_connected()
        self._record("current_app")
        return "com.example.app", ".MainActivity"

    def shell(self, command: str) -> str:
        self._require_connected()
        self._maybe_fail("shell")
        self._record("shell", command=command)
        return ""
