"""驱动工厂单测：显式构造、未实现驱动的显式报错、按 prefer 降级链。"""

from __future__ import annotations

import pytest

from vigil.device import (
    DriverConnectionError,
    DummyDriver,
    NoDriverAvailable,
    create_driver,
    known_drivers,
    normalize_kind,
    register_driver,
)
from vigil.device.base import DriverNotImplementedError, UnknownDriverError
from vigil.device.factory import connect_first


class BoomDriver(DummyDriver):
    """连接必失败的驱动，用来验证候选失败原因会被收集。"""

    KIND = "boom"

    def connect(self) -> None:
        raise DriverConnectionError("端口被占用")


def boom_factory(**_: object) -> BoomDriver:
    return BoomDriver(serial="boom-0")


# ---------------------------------------------------------------------- 归一化


def test_normalize_kind_maps_config_driver_name() -> None:
    assert normalize_kind("uiautomator2") == "adb"
    assert normalize_kind(" U2 ") == "adb"
    assert normalize_kind("dummy") == "dummy"


def test_known_drivers_lists_implemented_and_planned() -> None:
    kinds = known_drivers()
    assert "dummy" in kinds
    assert "adb" in kinds  # 已排期但未实现


# ---------------------------------------------------------------------- 显式构造


def test_create_dummy_driver() -> None:
    driver = create_driver("dummy")
    assert isinstance(driver, DummyDriver)
    assert driver.KIND == "dummy"


def test_create_planned_driver_raises_with_phase() -> None:
    """未实现的驱动必须显式报错并说明计划阶段，而不是静默回退到 dummy。"""
    with pytest.raises(DriverNotImplementedError) as excinfo:
        create_driver("appium-ios")

    assert excinfo.value.kind == "appium-ios"
    assert excinfo.value.planned == "未排期"
    assert "未排期" in str(excinfo.value)


def test_config_driver_name_resolves_to_adb_driver() -> None:
    """配置里写 uiautomator2，工厂要能造出 ADB 驱动。"""
    from vigil.device import AdbDriver

    driver = create_driver("uiautomator2")
    assert isinstance(driver, AdbDriver)
    assert driver.KIND == "adb"


def test_create_unknown_driver_lists_known_kinds() -> None:
    with pytest.raises(UnknownDriverError) as excinfo:
        create_driver("quantum")

    assert "quantum" in str(excinfo.value)
    assert "dummy" in str(excinfo.value)


# ---------------------------------------------------------------------- 注册表


def test_register_refuses_silent_override() -> None:
    register_driver("boom", boom_factory)
    try:
        with pytest.raises(ValueError, match="已注册"):
            register_driver("boom", boom_factory)
        register_driver("boom", boom_factory, replace=True)  # 显式覆盖才允许
    finally:
        from vigil.device import factory as factory_module

        factory_module._REGISTRY.pop("boom", None)


# ---------------------------------------------------------------------- 降级链


def test_connect_first_picks_first_working_driver() -> None:
    registry = {"boom": boom_factory, "dummy": DummyDriver}

    driver, failures = connect_first(["boom", "dummy"], registry=registry)

    assert isinstance(driver, DummyDriver)
    assert driver.connected
    assert [item.kind for item in failures] == ["boom"]
    assert "端口被占用" in failures[0].reason
    driver.disconnect()


def test_connect_first_no_candidate_raises() -> None:
    with pytest.raises(NoDriverAvailable):
        connect_first([])


def test_connect_first_collects_all_failure_reasons() -> None:
    registry = {"boom": boom_factory}

    with pytest.raises(NoDriverAvailable) as excinfo:
        connect_first(["boom", "quantum"], registry=registry)

    message = str(excinfo.value)
    assert "boom" in message and "端口被占用" in message
    assert "quantum" in message  # 未知驱动也算一个候选失败
    assert len(excinfo.value.failures) == 2
