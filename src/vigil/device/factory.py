"""驱动工厂。

两类入口：
- ``create_driver(kind)``：按 ``kind`` 字符串显式构造，拿到即用；
- ``connect_first(prefer)``：按 ``prefer`` 顺序逐个尝试，取到第一个连上的。

设计约束（刻意反着参考原型的做法）：
1. **未实现的驱动显式报错**，附带计划实现的阶段，而不是静默回退到 dummy
   ——避免"以为在真机上跑，其实跑的是假数据"。
2. 逐个尝试失败时**收集全部失败原因一次性抛出**，便于排查
   ——避免"没设备也照跑"式的静默。
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

from vigil.device.adb import AdbDriver
from vigil.device.base import DeviceError, Driver, DriverNotImplementedError, UnknownDriverError
from vigil.device.dummy import DummyDriver

__all__ = [
    "CandidateFailure",
    "NoDriverAvailable",
    "connect_first",
    "create_driver",
    "known_drivers",
    "normalize_kind",
    "register_driver",
]

DriverFactory = Callable[..., Driver]

# 已知但尚未实现的驱动 → 计划实现的阶段
_PLANNED: dict[str, str] = {
    "appium-ios": "未排期",
    "mobile-mcp": "未排期",
    "smart-run": "未排期",
}

# 配置里写的是驱动名（uiautomator2），工厂认的是驱动种类（adb）
_KIND_ALIASES: dict[str, str] = {
    "uiautomator2": "adb",
    "u2": "adb",
}

_REGISTRY: dict[str, DriverFactory] = {
    "dummy": DummyDriver,
    "adb": AdbDriver,
}


class NoDriverAvailable(DeviceError):
    """按 prefer 顺序尝试完毕，没有任何驱动可用。"""

    def __init__(self, failures: Iterable[CandidateFailure]) -> None:
        candidates = list(failures)
        detail = "\n".join(f"  - {item.kind}: {item.reason}" for item in candidates)
        super().__init__(
            f"没有任何驱动可用，已尝试 {len(candidates)} 个候选：\n{detail}" if candidates
            else "没有任何驱动可用（候选列表为空）"
        )
        self.failures = candidates


@dataclass(frozen=True)
class CandidateFailure:
    """单个候选驱动的失败原因。"""

    kind: str
    reason: str


def normalize_kind(kind: str) -> str:
    """把配置里的驱动名归一成驱动种类。"""
    normalized = kind.strip().lower()
    return _KIND_ALIASES.get(normalized, normalized)


def register_driver(kind: str, factory: DriverFactory, *, replace: bool = False) -> None:
    """注册驱动。默认拒绝覆盖已注册的 kind，避免测试里悄悄改掉全局注册表。"""
    key = normalize_kind(kind)
    if key in _REGISTRY and not replace:
        raise ValueError(f"驱动 {key!r} 已注册；确要覆盖请传 replace=True")
    _REGISTRY[key] = factory


def known_drivers() -> tuple[str, ...]:
    """已实现 + 已排期的驱动种类，供报错信息与 ``vigil doctor`` 使用。"""
    return tuple(sorted(set(_REGISTRY) | set(_PLANNED)))


def create_driver(kind: str, *, registry: Mapping[str, DriverFactory] | None = None, **kwargs: object) -> Driver:
    """按 kind 显式构造驱动。"""
    key = normalize_kind(kind)
    table = _REGISTRY if registry is None else registry
    factory = table.get(key)
    if factory is not None:
        return factory(**kwargs)
    if key in _PLANNED:
        raise DriverNotImplementedError(key, _PLANNED[key])
    raise UnknownDriverError(f"未知驱动 {kind!r}；已知驱动：{', '.join(known_drivers())}")


def connect_first(
    prefer: Iterable[str],
    *,
    registry: Mapping[str, DriverFactory] | None = None,
    **kwargs: object,
) -> tuple[Driver, list[CandidateFailure]]:
    """按 ``prefer`` 顺序逐个尝试，返回第一个连上的驱动与其余候选的失败原因。"""
    failures: list[CandidateFailure] = []
    for kind in prefer:
        try:
            driver = create_driver(kind, registry=registry, **kwargs)
            driver.connect()
        except Exception as exc:  # noqa: BLE001 - 任何失败都要换成下个候选，并记录原因
            failures.append(CandidateFailure(kind=normalize_kind(kind), reason=f"{type(exc).__name__}: {exc}"))
            continue
        return driver, failures
    raise NoDriverAvailable(failures)
