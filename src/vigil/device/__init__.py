"""设备层：驱动抽象、工厂与各驱动实现。

对外只暴露驱动相关类型；上层（runtime / orchestration）拿到的是 ``Driver`` 接口，
因此换驱动（本地 ADB → 云真机 → iOS）只改本层。

``Driver.screen_size`` 默认从截图 PNG 字节流解析，无需额外连接设备。
"""

from __future__ import annotations

from vigil.device.adb import AdbDriver
from vigil.device.base import (
    DRIVER_KINDS,
    PRESS_KEYS,
    DeviceError,
    Driver,
    DriverActionError,
    DriverConnectionError,
    DriverNotImplementedError,
    UnknownDriverError,
)
from vigil.device.dummy import DummyDriver, ScreenFixture
from vigil.device.factory import (
    CandidateFailure,
    NoDriverAvailable,
    connect_first,
    create_driver,
    known_drivers,
    normalize_kind,
    register_driver,
)
from vigil.device.png import make_png, png_size

__all__ = [
    "DRIVER_KINDS",
    "PRESS_KEYS",
    "AdbDriver",
    "CandidateFailure",
    "DeviceError",
    "Driver",
    "DriverActionError",
    "DriverConnectionError",
    "DriverNotImplementedError",
    "DummyDriver",
    "NoDriverAvailable",
    "ScreenFixture",
    "UnknownDriverError",
    "connect_first",
    "create_driver",
    "known_drivers",
    "make_png",
    "normalize_kind",
    "png_size",
    "register_driver",
]
