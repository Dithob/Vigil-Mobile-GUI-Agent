"""无设备驱动的行为契约单测。"""

from __future__ import annotations

import pytest

from vigil.device import (
    DriverActionError,
    DriverConnectionError,
    DummyDriver,
    ScreenFixture,
    make_png,
    png_size,
)
from vigil.device.base import Driver


class MinimalDriver(Driver):
    """只实现抽象方法，用来验证基类可选能力的默认行为。"""

    KIND = "minimal"

    def connect(self) -> None:
        self._connected = True

    def disconnect(self) -> None:
        self._connected = False

    def screenshot(self) -> bytes:
        return make_png(2, 3)

    def dump_xml(self) -> str:
        return "<hierarchy />"

    def tap(self, x: int, y: int) -> None:
        self.taps = getattr(self, "taps", []) + [(x, y)]

    def swipe(self, start_x: int, start_y: int, end_x: int, end_y: int, duration_ms: int = 300) -> None:
        return None

    def input_text(self, text: str) -> None:
        return None

    def press_key(self, key: str) -> None:
        return None


@pytest.fixture()
def driver() -> DummyDriver:
    instance = DummyDriver()
    instance.connect()
    return instance


# ---------------------------------------------------------------------- PNG


def test_png_size_round_trip() -> None:
    assert png_size(make_png(1, 1)) == (1, 1)
    assert png_size(make_png(1080, 2340)) == (1080, 2340)


def test_png_size_rejects_non_png() -> None:
    with pytest.raises(ValueError):
        png_size(b"not a png at all")


def test_screen_size_comes_from_screenshot(driver: DummyDriver) -> None:
    assert driver.screen_size() == (1080, 2340)


# ---------------------------------------------------------------------- 连接


def test_actions_require_connection() -> None:
    unconnected = DummyDriver()
    with pytest.raises(DriverConnectionError):
        unconnected.screenshot()
    with pytest.raises(DriverConnectionError):
        unconnected.tap(1, 2)


def test_connect_and_disconnect_are_recorded(driver: DummyDriver) -> None:
    driver.disconnect()
    assert driver.actions() == ["connect", "disconnect"]
    assert driver.connected is False


# ---------------------------------------------------------------------- 动作记录


def test_actions_are_recorded_in_order(driver: DummyDriver) -> None:
    driver.tap(10, 20)
    driver.input_text("你好")
    driver.swipe(1, 2, 3, 4, duration_ms=250)
    driver.press_key("back")
    driver.app_start("com.vendor.app", ".MainActivity")
    driver.app_stop("com.vendor.app")

    assert driver.actions() == [
        "connect",
        "tap",
        "input_text",
        "swipe",
        "press_key",
        "app_start",
        "app_stop",
    ]
    assert driver.events[1] == {"seq": 1, "action": "tap", "x": 10, "y": 20}
    assert driver.events[3]["duration_ms"] == 250


def test_press_key_rejects_unknown_key(driver: DummyDriver) -> None:
    with pytest.raises(ValueError, match="未知按键"):
        driver.press_key("teleport")


def test_double_tap_defaults_to_two_taps() -> None:
    minimal = MinimalDriver()
    minimal.connect()
    minimal.double_tap(5, 6)
    assert minimal.taps == [(5, 6), (5, 6)]


def test_optional_capabilities_raise_not_implemented() -> None:
    minimal = MinimalDriver()
    minimal.connect()
    with pytest.raises(NotImplementedError):
        minimal.long_press(1, 1)
    with pytest.raises(NotImplementedError):
        minimal.shell("ls")
    with pytest.raises(NotImplementedError):
        minimal.current_app()


# ---------------------------------------------------------------------- 屏幕回放


def test_screens_are_replayed_in_order() -> None:
    screens = [
        ScreenFixture(png=make_png(100, 200), xml="<a />", label="首页"),
        ScreenFixture(png=make_png(300, 400), xml="<b />", label="详情页"),
    ]
    driver = DummyDriver(screens=screens)
    driver.connect()

    assert png_size(driver.screenshot()) == (100, 200)
    assert driver.dump_xml() == "<a />"
    assert png_size(driver.screenshot()) == (300, 400)
    assert driver.dump_xml() == "<b />"


def test_screens_stick_to_last_frame_and_warn() -> None:
    driver = DummyDriver(screens=[ScreenFixture(png=make_png(9, 9), label="only")])
    driver.connect()

    assert png_size(driver.screenshot()) == (9, 9)
    assert png_size(driver.screenshot()) == (9, 9)
    assert driver.warnings and "回放完" in driver.warnings[0]


def test_fixture_can_omit_png_and_xml() -> None:
    driver = DummyDriver(screens=[ScreenFixture(label="empty")])
    driver.connect()

    assert png_size(driver.screenshot()) == (1080, 2340)  # 回落默认尺寸
    assert "hierarchy" in driver.dump_xml()  # 回落默认 UI 树


# ---------------------------------------------------------------------- 降级与失败注入


def test_xml_timeout_soft_degrades_to_empty_string() -> None:
    """UI 树抓取超时返回空串（软降级），但必须留下 warning，不能完全静默。"""
    driver = DummyDriver(xml_timeout_at=1)
    driver.connect()

    assert driver.dump_xml() != ""  # 第 0 次成功
    assert driver.dump_xml() == ""  # 第 1 次模拟超时
    assert any("超时" in item for item in driver.warnings)


def test_fail_on_raises_driver_action_error() -> None:
    driver = DummyDriver(fail_on={"tap"})
    driver.connect()

    with pytest.raises(DriverActionError):
        driver.tap(1, 2)
    assert driver.events[-1]["failed"] is True


def test_default_xml_contains_locatable_nodes(driver: DummyDriver) -> None:
    xml = driver.dump_xml()
    assert 'resource-id="com.example.app:id/start"' in xml
    assert 'text="开始"' in xml
