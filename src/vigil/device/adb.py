"""ADB 驱动（Android 真机 / 模拟器）。

三条降级链都是「逐级尝试、把每一级的失败原因收集起来」：
- **截图**：uiautomator2 直取 → adbutils 取图 → ``screencap`` 落盘再 pull；
- **UI 树**：uiautomator2 ``dump_hierarchy`` → ``uiautomator dump`` 落盘再 pull；
  全部失败时**返回空串并记 warning**（软降级，不让抓取失败打死用例，
  但感知层能据此与"页面确实没有节点"区分开）。
- **输入中文**：走 IME（uiautomator2 ``send_keys`` / ADBKeyboard 广播）→ 纯 ASCII 走
  ``input text``。**都不行就报错**，不假装输入成功——静默失败会让用例在错误的前提下继续跑。

为便于无设备单测，``uia2`` / ``adb`` 两个底层对象都可注入。
"""

from __future__ import annotations

import base64
import io
import posixpath
import re
import time
from typing import Any

from vigil.device.base import (
    PRESS_KEYS,
    Driver,
    DriverActionError,
    DriverConnectionError,
)

__all__ = ["AdbDriver"]

_KEYCODES = {
    "back": 4,
    "home": 3,
    "enter": 66,
    "recent": 187,
    "menu": 82,
    "volume_up": 24,
    "volume_down": 25,
}

_REMOTE_SHOT = "/sdcard/vigil_screenshot.png"
_REMOTE_DUMP = "/sdcard/vigil_window_dump.xml"
_XML_DECL = re.compile(r"<\?xml[^>]*\?>")


class AdbDriver(Driver):
    """基于 uiautomator2 + adbutils 的驱动。"""

    KIND = "adb"

    def __init__(
        self,
        *,
        serial: str = "",
        implicit_wait: int = 10,
        settle_delay: float = 0.5,
        uia2: Any | None = None,
        adb: Any | None = None,
        screenshot_timeout: int = 20,
    ) -> None:
        super().__init__(serial=serial)
        self.implicit_wait = implicit_wait
        self.settle_delay = settle_delay
        self.screenshot_timeout = screenshot_timeout
        self._uia2 = uia2
        self._adb = adb
        self.warnings: list[str] = []

    # ------------------------------------------------------------------ 生命周期

    def _build_uia2(self) -> Any:
        try:
            import uiautomator2 as u2
        except ImportError as exc:  # pragma: no cover - 依赖缺失
            raise DriverConnectionError("未安装 uiautomator2，无法建立 ADB 连接") from exc
        target = self.serial or None
        try:
            device = u2.connect(target)
        except Exception as exc:  # noqa: BLE001 - 任何连接异常都归一成连接错误
            raise DriverConnectionError(
                f"uiautomator2 连接失败（serial={target or '自动'}）：{type(exc).__name__}: {exc}。"
                f"检查 `adb devices` 是否有且只有一台在线设备。"
            ) from exc
        return device

    def _build_adb(self) -> Any:
        try:
            import adbutils
        except ImportError as exc:  # pragma: no cover - 依赖缺失
            raise DriverConnectionError("未安装 adbutils，无法使用 adb 回退通道") from exc
        try:
            return adbutils.adb.device(serial=self.serial) if self.serial else adbutils.adb.device()
        except Exception as exc:  # noqa: BLE001
            raise DriverConnectionError(f"adbutils 连接失败：{type(exc).__name__}: {exc}") from exc

    @property
    def uia2(self) -> Any:
        if self._uia2 is None:
            self._uia2 = self._build_uia2()
        return self._uia2

    @property
    def adb(self) -> Any:
        if self._adb is None:
            self._adb = self._build_adb()
        return self._adb

    def connect(self) -> None:
        if self._connected:
            return
        try:
            info = self.uia2.info
        except DriverConnectionError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise DriverConnectionError(
                f"设备就绪检查失败：{type(exc).__name__}: {exc}。"
                f"检查 `adb devices` 是否有且只有一台在线设备。"
            ) from exc
        if isinstance(info, dict) and info.get("serial"):
            self.serial = str(info["serial"])
        self._connected = True

    def disconnect(self) -> None:
        self._connected = False

    # ------------------------------------------------------------------ 截图（三级降级）

    def _shot_via_uia2(self) -> bytes | None:
        try:
            data = self.uia2.screenshot(format="raw")
        except Exception as exc:  # noqa: BLE001
            self.warnings.append(f"uiautomator2 截图失败：{type(exc).__name__}: {exc}")
            return None
        return bytes(data) if data else None

    def _shot_via_adbutils(self) -> bytes | None:
        try:
            image = self.adb.screenshot()
        except Exception as exc:  # noqa: BLE001
            self.warnings.append(f"adbutils 截图失败：{type(exc).__name__}: {exc}")
            return None
        if image is None:
            return None
        try:
            buffer = io.BytesIO()
            image.save(buffer, format="PNG")
        except Exception as exc:  # noqa: BLE001
            self.warnings.append(f"adbutils 截图转 PNG 失败：{type(exc).__name__}: {exc}")
            return None
        return buffer.getvalue()

    def _shot_via_screencap(self) -> bytes | None:
        try:
            self.uia2.shell(f"screencap -p {_REMOTE_SHOT}")
            local = self._pull(_REMOTE_SHOT)
        except Exception as exc:  # noqa: BLE001
            self.warnings.append(f"screencap 落盘再 pull 失败：{type(exc).__name__}: {exc}")
            return None
        return local

    def _pull(self, remote_path: str) -> bytes | None:
        """把远端文件拉回内存。优先走 adb 的 pull 到内存实现。"""
        try:
            stream = self.adb.sync.read_bytes(remote_path)  # adbutils 提供
        except AttributeError:  # pragma: no cover - 老版本 adbutils
            stream = None
        except Exception as exc:  # noqa: BLE001
            self.warnings.append(f"pull {remote_path} 失败：{type(exc).__name__}: {exc}")
            return None
        if stream is not None:
            return bytes(stream)
        try:
            return bytes(self.adb.sync.pull(remote_path))
        except Exception as exc:  # noqa: BLE001
            self.warnings.append(f"pull {remote_path} 失败：{type(exc).__name__}: {exc}")
            return None

    def screenshot(self) -> bytes:
        self._require_connected()
        for attempt in (self._shot_via_uia2, self._shot_via_adbutils, self._shot_via_screencap):
            data = attempt()
            if data:
                return data
        raise DriverActionError(
            "三级截图通道全部失败：" + "；".join(self.warnings[-3:] or ["无更多信息"])
        )

    # ------------------------------------------------------------------ UI 树（两级降级）

    def _xml_via_uia2(self) -> str | None:
        try:
            xml = self.uia2.dump_hierarchy()
        except Exception as exc:  # noqa: BLE001
            self.warnings.append(f"uiautomator2 dump_hierarchy 失败：{type(exc).__name__}: {exc}")
            return None
        return xml if isinstance(xml, str) and xml.strip() else None

    def _xml_via_dump_file(self) -> str | None:
        try:
            self.uia2.shell(f"uiautomator dump {_REMOTE_DUMP}")
            raw = self._pull(_REMOTE_DUMP)
        except Exception as exc:  # noqa: BLE001
            self.warnings.append(f"uiautomator dump 落盘再 pull 失败：{type(exc).__name__}: {exc}")
            return None
        if not raw:
            return None
        text = raw.decode("utf-8", errors="replace")
        return _XML_DECL.sub("", text).strip() or None

    def dump_xml(self) -> str:
        """抓取 UI 树。**全部失败时返回空串并记 warning**（软降级，不抛异常）。"""
        self._require_connected()
        for attempt in (self._xml_via_uia2, self._xml_via_dump_file):
            xml = attempt()
            if xml:
                return xml
        self.warnings.append(
            "UI 树两级抓取均失败，已软降级为空串；"
            "上层无法区分'抓取失败'与'页面确实没有节点'，请结合截图与上面的具体错误判断"
        )
        return ""

    # ------------------------------------------------------------------ 动作

    def _settle(self) -> None:
        if self.settle_delay > 0:
            time.sleep(self.settle_delay)

    def tap(self, x: int, y: int) -> None:
        self._require_connected()
        try:
            self.uia2.click(x, y)
        except Exception as exc:  # noqa: BLE001
            raise DriverActionError(f"点击 ({x},{y}) 失败：{type(exc).__name__}: {exc}") from exc
        self._settle()

    def swipe(
        self, start_x: int, start_y: int, end_x: int, end_y: int, duration_ms: int = 300
    ) -> None:
        self._require_connected()
        try:
            self.uia2.swipe(start_x, start_y, end_x, end_y, duration=duration_ms / 1000)
        except Exception as exc:  # noqa: BLE001
            raise DriverActionError(
                f"滑动 ({start_x},{start_y})→({end_x},{end_y}) 失败：{type(exc).__name__}: {exc}"
            ) from exc
        self._settle()

    def long_press(self, x: int, y: int, duration_ms: int = 600) -> None:
        self._require_connected()
        try:
            self.uia2.long_click(x, y, duration=duration_ms / 1000)
        except Exception as exc:  # noqa: BLE001
            raise DriverActionError(f"长按 ({x},{y}) 失败：{type(exc).__name__}: {exc}") from exc
        self._settle()

    def press_key(self, key: str) -> None:
        self._require_connected()
        if key not in PRESS_KEYS:
            raise ValueError(f"未知按键 {key!r}，可选：{', '.join(PRESS_KEYS)}")
        try:
            self.uia2.press(key if key != "enter" else "enter")
        except Exception:  # noqa: BLE001 - 回退到 keycode
            try:
                self.uia2.shell(f"input keyevent {_KEYCODES[key]}")
            except Exception as exc:  # noqa: BLE001
                raise DriverActionError(f"按键 {key} 失败：{type(exc).__name__}: {exc}") from exc

    # ------------------------------------------------------------------ 输入（中文回退链）

    def _input_via_uia2(self, text: str) -> str | None:
        try:
            self.uia2.send_keys(text)
        except Exception as exc:  # noqa: BLE001
            return f"uiautomator2 send_keys 失败：{type(exc).__name__}: {exc}"
        return None

    def _input_via_adb_keyboard(self, text: str) -> str | None:
        """ADBKeyboard 方案：需要把它的输入法设为当前 IME，否则广播不会生效。"""
        try:
            current_ime = str(self.uia2.shell("settings get secure default_input_method") or "")
        except Exception as exc:  # noqa: BLE001
            return f"读取当前输入法失败：{type(exc).__name__}: {exc}"
        if "adbkeyboard" not in current_ime.lower():
            return "当前输入法不是 ADBKeyboard，跳过该回退"
        payload = base64.b64encode(text.encode("utf-8")).decode("ascii")
        try:
            self.uia2.shell(f"am broadcast -a ADB_INPUT_B64 --es msg {payload}")
        except Exception as exc:  # noqa: BLE001
            return f"ADBKeyboard 广播失败：{type(exc).__name__}: {exc}"
        return None

    def _input_via_input_text(self, text: str) -> str | None:
        if not text.isascii():
            return "非 ASCII 文本无法走 `input text`（中文/emoji 会丢字符）"
        escaped = text.replace(" ", "%s").replace("'", "\\'")
        try:
            self.uia2.shell(f"input text '{escaped}'")
        except Exception as exc:  # noqa: BLE001
            return f"input text 失败：{type(exc).__name__}: {exc}"
        return None

    def input_text(self, text: str) -> None:
        """输入文本。**所有通道都失败时报错**，不静默成功。"""
        self._require_connected()
        errors: list[str] = []
        for attempt in (self._input_via_uia2, self._input_via_adb_keyboard, self._input_via_input_text):
            reason = attempt(text)
            if reason is None:
                self._settle()
                return
            errors.append(f"{attempt.__name__.removeprefix('_input_via_')}: {reason}")
        raise DriverActionError(
            "输入文本的三条通道都失败（中文输入需要装 ADBKeyboard 并设为当前输入法）：\n"
            + "\n".join(f"  - {item}" for item in errors)
        )

    # ------------------------------------------------------------------ 应用与深链

    def app_start(self, package: str, activity: str | None = None) -> None:
        self._require_connected()
        try:
            if activity:
                self.uia2.app_start(package, activity=activity)
            else:
                self.uia2.app_start(package)
        except Exception as exc:  # noqa: BLE001
            raise DriverActionError(f"启动 {package} 失败：{type(exc).__name__}: {exc}") from exc
        self._settle()

    def app_stop(self, package: str) -> None:
        self._require_connected()
        try:
            self.uia2.app_stop(package)
        except Exception as exc:  # noqa: BLE001
            raise DriverActionError(f"停止 {package} 失败：{type(exc).__name__}: {exc}") from exc

    def open_schema(self, url: str) -> None:
        """打开 schema 深链（比一步步点 UI 更稳定，是首选的到达方式）。"""
        self._require_connected()
        try:
            self.uia2.open_url(url)
        except Exception as exc:  # noqa: BLE001
            raise DriverActionError(f"打开深链 {url} 失败：{type(exc).__name__}: {exc}") from exc
        self._settle()

    def current_app(self) -> tuple[str, str]:
        self._require_connected()
        try:
            info = self.uia2.app_current()
        except Exception as exc:  # noqa: BLE001
            raise DriverActionError(f"取当前应用失败：{type(exc).__name__}: {exc}") from exc
        return str(info.get("package", "")), str(info.get("activity", ""))

    def shell(self, command: str) -> str:
        self._require_connected()
        try:
            return str(self.uia2.shell(command))
        except Exception as exc:  # noqa: BLE001
            raise DriverActionError(f"执行 shell 失败：{type(exc).__name__}: {exc}") from exc

    def app_version(self, package: str) -> str:
        """取已安装的 versionName——用于校验「用例验证过的版本」与当前版本是否一致。"""
        self._require_connected()
        output = self.shell(f"dumpsys package {package} | grep versionName")
        match = re.search(r"versionName=(\S+)", output or "")
        return match.group(1) if match else ""

    def remote_path(self, name: str) -> str:
        return posixpath.join("/sdcard", name)
