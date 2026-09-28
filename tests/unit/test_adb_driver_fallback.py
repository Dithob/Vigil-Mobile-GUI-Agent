"""ADB 驱动降级链单测（全程无真机，底层对象用假的注入）。

覆盖四条链：截图三级、UI 树两级、中文输入三条通道、连接失败归一。
重点不是"能连上设备"，而是**降级顺序正确、失败原因可读、该软降级的软降级**。
"""

from __future__ import annotations

import pytest
from PIL import Image

from vigil.device import AdbDriver, DriverActionError, DriverConnectionError
from vigil.device.png import make_png, png_size

REMOTE_SHOT = "/sdcard/vigil_screenshot.png"
REMOTE_DUMP = "/sdcard/vigil_window_dump.xml"
DUMP_XML = '<?xml version="1.0" encoding="UTF-8"?><hierarchy><node bounds="[0,0][10,10]" text="ok"/></hierarchy>'


class FakeUia2:
    """够用的 uiautomator2 替身：按关键字回放 shell 结果，可注入各接口的失败。"""

    def __init__(
        self,
        *,
        info: dict[str, object] | None = None,
        info_error: Exception | None = None,
        screenshot: bytes | None = None,
        screenshot_error: Exception | None = None,
        hierarchy: str | None = None,
        hierarchy_error: Exception | None = None,
        shell: dict[str, object] | None = None,
        send_keys_error: Exception | None = None,
        press_error: Exception | None = None,
    ) -> None:
        self._info = info if info is not None else {"serial": "fake-serial"}
        self.info_error = info_error
        self._screenshot = screenshot
        self.screenshot_error = screenshot_error
        self._hierarchy = hierarchy
        self.hierarchy_error = hierarchy_error
        self._shell = shell or {}
        self.send_keys_error = send_keys_error
        self.press_error = press_error
        self.shell_calls: list[str] = []
        self.clicks: list[tuple[int, int]] = []

    @property
    def info(self) -> dict[str, object]:
        if self.info_error is not None:
            raise self.info_error
        return self._info

    def screenshot(self, format: str | None = None) -> bytes | None:
        if self.screenshot_error is not None:
            raise self.screenshot_error
        return self._screenshot

    def shell(self, command: str) -> str:
        self.shell_calls.append(command)
        for keyword, value in self._shell.items():
            if keyword in command:
                if isinstance(value, Exception):
                    raise value
                return str(value)
        return ""

    def dump_hierarchy(self) -> str | None:
        if self.hierarchy_error is not None:
            raise self.hierarchy_error
        return self._hierarchy

    def send_keys(self, text: str) -> None:
        if self.send_keys_error is not None:
            raise self.send_keys_error

    def click(self, x: int, y: int) -> None:
        self.clicks.append((x, y))

    def swipe(self, *args: object, **kwargs: object) -> None:
        return None

    def long_click(self, x: int, y: int, duration: float = 0.6) -> None:
        return None

    def press(self, key: str) -> None:
        if self.press_error is not None:
            raise self.press_error

    def app_start(self, package: str, activity: str | None = None) -> None:
        return None

    def app_stop(self, package: str) -> None:
        return None

    def open_url(self, url: str) -> None:
        return None

    def app_current(self) -> dict[str, str]:
        return {"package": "com.vendor.app", "activity": ".MainActivity"}


class FakeSync:
    def __init__(self, files: dict[str, bytes] | None = None, *, error: Exception | None = None) -> None:
        self.files = files or {}
        self.error = error

    def read_bytes(self, path: str) -> bytes | None:
        if self.error is not None:
            raise self.error
        return self.files.get(path)

    def pull(self, path: str) -> bytes:
        raise FileNotFoundError(path)


class FakeAdb:
    def __init__(
        self,
        *,
        screenshot: Image.Image | None = None,
        screenshot_error: Exception | None = None,
        files: dict[str, bytes] | None = None,
        sync_error: Exception | None = None,
    ) -> None:
        self._screenshot = screenshot
        self.screenshot_error = screenshot_error
        self.sync = FakeSync(files, error=sync_error)

    def screenshot(self) -> Image.Image | None:
        if self.screenshot_error is not None:
            raise self.screenshot_error
        return self._screenshot


def build_driver(uia2: FakeUia2 | None = None, adb: FakeAdb | None = None) -> AdbDriver:
    driver = AdbDriver(
        serial="fake-serial",
        uia2=uia2 if uia2 is not None else FakeUia2(),
        adb=adb if adb is not None else FakeAdb(),
        settle_delay=0,
    )
    driver.connect()
    return driver


# ---------------------------------------------------------------------- 连接


def test_connect_reads_serial_from_device_info() -> None:
    uia2 = FakeUia2(info={"serial": "ABC123"})

    driver = AdbDriver(uia2=uia2, adb=FakeAdb(), settle_delay=0)
    driver.connect()

    assert driver.serial == "ABC123"
    assert driver.connected is True
    driver.disconnect()
    assert driver.connected is False


def test_connect_failure_is_wrapped_with_hint() -> None:
    uia2 = FakeUia2(info_error=RuntimeError("device offline"))

    driver = AdbDriver(uia2=uia2, adb=FakeAdb(), settle_delay=0)

    with pytest.raises(DriverConnectionError) as excinfo:
        driver.connect()
    assert "adb devices" in str(excinfo.value)


def test_actions_require_connected_driver() -> None:
    driver = AdbDriver(uia2=FakeUia2(), adb=FakeAdb(), settle_delay=0)

    with pytest.raises(DriverConnectionError):
        driver.screenshot()
    with pytest.raises(DriverConnectionError):
        driver.tap(1, 2)


# ---------------------------------------------------------------------- 截图三级


def test_uia2_screenshot_is_first_choice() -> None:
    expected = make_png(1080, 2340)
    driver = build_driver(FakeUia2(screenshot=expected))

    assert driver.screenshot() == expected


def test_screenshot_falls_back_to_adbutils() -> None:
    image = Image.new("RGB", (720, 1280), (10, 20, 30))
    driver = build_driver(
        FakeUia2(screenshot_error=RuntimeError("uia2 截图挂")),
        FakeAdb(screenshot=image),
    )

    data = driver.screenshot()

    assert png_size(data) == (720, 1280)
    assert any("uiautomator2 截图失败" in message for message in driver.warnings)


def test_screenshot_falls_back_to_screencap_and_pull() -> None:
    pulled = make_png(320, 640)
    driver = build_driver(
        FakeUia2(screenshot_error=RuntimeError("uia2 截图挂")),
        FakeAdb(screenshot_error=RuntimeError("adbutils 截图挂"), files={REMOTE_SHOT: pulled}),
    )

    assert png_size(driver.screenshot()) == (320, 640)


def test_all_screenshot_channels_fail_with_readable_reasons() -> None:
    driver = build_driver(
        FakeUia2(screenshot_error=RuntimeError("uia2 挂"), shell={"screencap": RuntimeError("screencap 挂")}),
        FakeAdb(screenshot_error=RuntimeError("adbutils 挂")),
    )

    with pytest.raises(DriverActionError) as excinfo:
        driver.screenshot()

    message = str(excinfo.value)
    assert "三级截图通道全部失败" in message
    assert "uia2 挂" in message


# ---------------------------------------------------------------------- UI 树两级


def test_dump_xml_uses_uia2_first() -> None:
    driver = build_driver(FakeUia2(hierarchy=DUMP_XML))

    assert driver.dump_xml() == DUMP_XML


def test_dump_xml_falls_back_to_dump_file() -> None:
    """uiautomator2 的 dump_hierarchy 挂了，就走 uiautomator dump 落盘再 pull。"""
    driver = build_driver(
        FakeUia2(hierarchy_error=RuntimeError("dump_history 挂")),
        FakeAdb(files={REMOTE_DUMP: DUMP_XML.encode("utf-8")}),
    )

    xml = driver.dump_xml()

    assert "<?xml" not in xml  # 声明行被清掉，便于直接交给解析器
    assert 'text="ok"' in xml


def test_dump_xml_soft_degrades_to_empty_string() -> None:
    """两级都失败：返回空串 + warning（不让抓取失败打死用例）。"""
    driver = build_driver(
        FakeUia2(hierarchy_error=RuntimeError("dump_history 挂")),
        FakeAdb(sync_error=RuntimeError("pull 挂")),
    )

    assert driver.dump_xml() == ""
    assert any("软降级为空串" in message for message in driver.warnings)
    assert any("无法区分" in message for message in driver.warnings)


# ---------------------------------------------------------------------- 输入三条通道


def test_input_text_prefers_send_keys() -> None:
    driver = build_driver()

    driver.input_text("你好")

    assert driver.warnings == []


def test_input_text_ascii_falls_back_to_input_text() -> None:
    uia2 = FakeUia2(send_keys_error=RuntimeError("ime 未就绪"), shell={"default_input_method": "com.android.inputmethod"})
    driver = build_driver(uia2)

    driver.input_text("hello world")

    assert any("input text 'hello%sworld'" in call for call in uia2.shell_calls)


def test_input_text_uses_adb_keyboard_when_ime_matches() -> None:
    uia2 = FakeUia2(
        send_keys_error=RuntimeError("ime 未就绪"),
        shell={"default_input_method": "com.android.adbkeyboard/.AdbIME"},
    )
    driver = build_driver(uia2)

    driver.input_text("你好")

    assert any("ADB_INPUT_B64" in call for call in uia2.shell_calls)


def test_input_text_chinese_without_helper_reports_all_reasons() -> None:
    """中文输入没有 IME 助手时必须报错，不能静默"输了个空"。"""
    uia2 = FakeUia2(
        send_keys_error=RuntimeError("ime 未就绪"),
        shell={"default_input_method": "com.android.inputmethod"},
    )
    driver = build_driver(uia2)

    with pytest.raises(DriverActionError) as excinfo:
        driver.input_text("你好")

    message = str(excinfo.value)
    assert "三条通道都失败" in message
    assert "ADBKeyboard" in message
    assert "非 ASCII" in message


def test_input_text_reports_when_every_channel_errors() -> None:
    uia2 = FakeUia2(
        send_keys_error=RuntimeError("send_keys 挂"),
        shell={
            "default_input_method": RuntimeError("settings 挂"),
            "input text": RuntimeError("input 挂"),
        },
    )
    driver = build_driver(uia2)

    with pytest.raises(DriverActionError) as excinfo:
        driver.input_text("plain-ascii")

    assert "settings 挂" in str(excinfo.value)


# ---------------------------------------------------------------------- 其它动作


def test_tap_forwards_coordinates() -> None:
    uia2 = FakeUia2()
    driver = build_driver(uia2)

    driver.tap(120, 340)

    assert uia2.clicks == [(120, 340)]


def test_press_key_falls_back_to_keyevent() -> None:
    uia2 = FakeUia2(press_error=RuntimeError("press 不支持"))
    driver = build_driver(uia2)

    driver.press_key("back")

    assert any("input keyevent 4" in call for call in uia2.shell_calls)


def test_press_key_rejects_unknown_key() -> None:
    driver = build_driver()

    with pytest.raises(ValueError, match="未知按键"):
        driver.press_key("teleport")


def test_app_version_is_parsed_from_dumpsys() -> None:
    driver = build_driver(FakeUia2(shell={"dumpsys": "    versionName=3.14.159"}))

    assert driver.app_version("com.vendor.app") == "3.14.159"


def test_app_version_returns_empty_when_absent() -> None:
    driver = build_driver(FakeUia2(shell={"dumpsys": "no version here"}))

    assert driver.app_version("com.vendor.app") == ""


def test_current_app_returns_package_and_activity() -> None:
    driver = build_driver()

    assert driver.current_app() == ("com.vendor.app", ".MainActivity")


def test_open_schema_is_supported() -> None:
    driver = build_driver()

    driver.open_schema("mapapp://map/search?keyword=x")  # 不应抛异常


def test_remote_path_helper() -> None:
    driver = build_driver()

    assert driver.remote_path("a.png") == "/sdcard/a.png"
