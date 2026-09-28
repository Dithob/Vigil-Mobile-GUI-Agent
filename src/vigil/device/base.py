"""设备驱动抽象基类。

核心层把「操作一台真机」收敛成一组最小原语，向上只暴露这些原语。
约定：
- **必须实现**的原语见 ``Driver`` 的抽象方法；其余为可选能力，带默认实现，
  默认实现要么转调（``double_tap`` 连点两次）、要么显式抛 ``NotImplementedError``
  （``long_press`` / pinch / shell / 录屏）——**不做静默兜底**。
- 截图与 UI 树是两件事：驱动只负责"拿到字节/拿到字符串"，
  解析、缓存与降级策略属于感知层（``vigil.perception``，Phase 1）。
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from vigil.device.png import png_size

__all__ = [
    "DRIVER_KINDS",
    "DeviceError",
    "Driver",
    "DriverActionError",
    "DriverConnectionError",
    "DriverNotImplementedError",
    "UnknownDriverError",
]

# 原型侧的驱动种类口径（Vigil 逐步补齐，未实现的显式报错而不是假装可用）
DRIVER_KINDS = ("dummy", "adb", "appium-ios", "mobile-mcp", "smart-run")

PRESS_KEYS = ("back", "home", "enter", "recent", "menu", "volume_up", "volume_down")


class DeviceError(RuntimeError):
    """设备层错误基类。"""


class DriverConnectionError(DeviceError):
    """连接/断开失败，或未连接就调用动作。"""


class DriverActionError(DeviceError):
    """设备动作执行失败。"""


class UnknownDriverError(DeviceError):
    """驱动种类未注册。"""


class DriverNotImplementedError(UnknownDriverError):
    """驱动种类已知但尚未实现，附带计划实现的阶段。"""

    def __init__(self, kind: str, planned: str) -> None:
        super().__init__(f"驱动 {kind!r} 尚未实现（计划在 {planned} 提供）")
        self.kind = kind
        self.planned = planned


class Driver(ABC):
    """一台设备的抽象。子类只需实现抽象方法。"""

    KIND: str = "base"

    def __init__(self, *, serial: str = "", **_: object) -> None:
        self.serial = serial
        self._connected = False

    # ------------------------------------------------------------------ 生命周期

    @property
    def connected(self) -> bool:
        return self._connected

    @abstractmethod
    def connect(self) -> None:
        """建立连接。多次调用应幂等。"""

    @abstractmethod
    def disconnect(self) -> None:
        """释放连接。未连接时调用应幂等。"""

    def __enter__(self) -> Driver:
        self.connect()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.disconnect()

    def _require_connected(self) -> None:
        if not self._connected:
            raise DriverConnectionError(f"驱动 {self.KIND!r} 尚未连接，先调用 connect()")

    # ------------------------------------------------------------------ 采集原语

    @abstractmethod
    def screenshot(self) -> bytes:
        """返回 PNG 字节流。"""

    @abstractmethod
    def dump_xml(self) -> str:
        """返回当前界面的 UI 树 XML 字符串。

        抓取失败时应返回**空串**并记 warning（软降级），不要抛异常——
        但调用方必须能区分"页面确实没有可定位元素"与"抓取失败"，
        因此感知层对空串一律记 warning（见 ``vigil.perception``）。
        """

    def screen_size(self) -> tuple[int, int]:
        """默认从截图的 PNG 字节流解析分辨率，避免为了量尺寸多连一次设备。"""
        return png_size(self.screenshot())

    # ------------------------------------------------------------------ 动作原语

    @abstractmethod
    def tap(self, x: int, y: int) -> None: ...

    @abstractmethod
    def swipe(
        self, start_x: int, start_y: int, end_x: int, end_y: int, duration_ms: int = 300
    ) -> None: ...

    @abstractmethod
    def input_text(self, text: str) -> None: ...

    @abstractmethod
    def press_key(self, key: str) -> None: ...

    # ------------------------------------------------------------------ 可选能力

    def double_tap(self, x: int, y: int, interval_ms: int = 100) -> None:
        """默认实现：连点两次。"""
        self.tap(x, y)
        self.tap(x, y)

    def long_press(self, x: int, y: int, duration_ms: int = 600) -> None:
        raise NotImplementedError(f"驱动 {self.KIND!r} 未实现 long_press")

    def app_start(self, package: str, activity: str | None = None) -> None:
        raise NotImplementedError(f"驱动 {self.KIND!r} 未实现 app_start")

    def app_stop(self, package: str) -> None:
        raise NotImplementedError(f"驱动 {self.KIND!r} 未实现 app_stop")

    def open_schema(self, url: str) -> None:
        raise NotImplementedError(f"驱动 {self.KIND!r} 未实现 open_schema")

    def current_app(self) -> tuple[str, str]:
        raise NotImplementedError(f"驱动 {self.KIND!r} 未实现 current_app")

    def shell(self, command: str) -> str:
        raise NotImplementedError(f"驱动 {self.KIND!r} 未实现 shell")
