"""定位策略追踪器。

作用是把「这次是怎么找到的」变成可查询的数据：命中的层级、来源、
链式位次、命中框与置信度；全 miss 时把尝试过的源拼成链条记下来。

报告里能因此回答"是先试了结构和文字才走到视觉定位"这类问题——
而不是只给一个"没找到"。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime

from vigil.perception.types import BBox

__all__ = [
    "HitRecord",
    "MissRecord",
    "StrategyTracker",
    "activate",
    "current",
    "deactivate",
]


def _now() -> str:
    return datetime.now(UTC).astimezone().isoformat(timespec="seconds")


@dataclass(frozen=True)
class HitRecord:
    chain_key: str
    alias: str
    level: str
    position: int
    bbox: BBox
    screen_label: str = ""
    confidence: float = 1.0
    at: str = field(default_factory=_now)

    def to_dict(self) -> dict[str, object]:
        return {
            "chain_key": self.chain_key,
            "alias": self.alias,
            "level": self.level,
            "position": self.position,
            "bbox_px": [self.bbox.x1, self.bbox.y1, self.bbox.x2, self.bbox.y2],
            "screen_label": self.screen_label,
            "confidence": self.confidence,
            "at": self.at,
        }


@dataclass(frozen=True)
class MissRecord:
    chain_key: str
    tried: list[str]
    screen_label: str = ""
    at: str = field(default_factory=_now)

    def to_dict(self) -> dict[str, object]:
        return {
            "chain_key": self.chain_key,
            "tried": list(self.tried),
            "chain_display": " → ".join(self.tried),
            "screen_label": self.screen_label,
            "at": self.at,
        }


class StrategyTracker:
    """一次执行内的定位追踪。"""

    def __init__(self) -> None:
        self.hits: list[HitRecord] = []
        self.misses: list[MissRecord] = []

    # ------------------------------------------------------------------ 记录

    def record_hit(
        self,
        *,
        chain_key: str,
        alias: str,
        level: str,
        position: int,
        bbox: BBox,
        screen_label: str = "",
        confidence: float = 1.0,
    ) -> HitRecord:
        record = HitRecord(
            chain_key=chain_key,
            alias=alias,
            level=level,
            position=position,
            bbox=bbox,
            screen_label=screen_label,
            confidence=confidence,
        )
        self.hits.append(record)
        return record

    def record_miss(self, *, chain_key: str, tried: list[str], screen_label: str = "") -> MissRecord:
        record = MissRecord(chain_key=chain_key, tried=list(tried), screen_label=screen_label)
        self.misses.append(record)
        return record

    # ------------------------------------------------------------------ 汇总

    def level_distribution(self) -> dict[str, int]:
        """命中的层级分布，如 ``{"L1": 12, "L3": 2}``。"""
        distribution: dict[str, int] = {}
        for record in self.hits:
            distribution[record.level] = distribution.get(record.level, 0) + 1
        return dict(sorted(distribution.items()))

    def source_distribution(self) -> dict[str, int]:
        distribution: dict[str, int] = {}
        for record in self.hits:
            distribution[record.alias] = distribution.get(record.alias, 0) + 1
        return dict(sorted(distribution.items(), key=lambda item: (-item[1], item[0])))

    def used_fallback(self) -> bool:
        """是否用到了 L3 及更弱的证据源。"""
        return any(record.level in {"L3", "L4", "L5"} for record in self.hits)

    def reset(self) -> None:
        self.hits.clear()
        self.misses.clear()

    def to_dict(self) -> dict[str, object]:
        return {
            "hit_count": len(self.hits),
            "miss_count": len(self.misses),
            "level_distribution": self.level_distribution(),
            "source_distribution": self.source_distribution(),
            "used_weak_evidence": self.used_fallback(),
            "hits": [record.to_dict() for record in self.hits],
            "misses": [record.to_dict() for record in self.misses],
        }


_ACTIVE: StrategyTracker | None = None


def activate(tracker: StrategyTracker | None = None) -> StrategyTracker:
    """激活追踪器（通常是上下文构造时调用一次）。"""
    global _ACTIVE
    _ACTIVE = tracker if tracker is not None else StrategyTracker()
    return _ACTIVE


def deactivate() -> None:
    global _ACTIVE
    _ACTIVE = None


def current() -> StrategyTracker | None:
    return _ACTIVE
