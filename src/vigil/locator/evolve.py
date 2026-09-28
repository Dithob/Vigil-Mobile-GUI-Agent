"""定位自进化：跨执行持久化的命中率缓存。

规则（与参考原型一致）：同一条链里，**任一证据源的样本数达到 ``min_samples``（默认 3）**
就按命中率降序重排推荐顺序，用例无需显式调用；样本不足时保持作者写的顺序不动。

为什么要它：作者写 `or_xml(...).or_text(...)` 时并不知道在这个机型/这个 App 版本上
哪条证据源更稳；跑几次之后框架自己就能看出来，并把更稳的那条提到前面。

缓存文件默认落在 ``outputs/reports/locator_hit_rates.json``（产物目录，不进版本控制）。
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

__all__ = ["DEFAULT_CACHE_PATH", "EvolveCache", "SourceStat"]

DEFAULT_CACHE_PATH = Path("outputs/reports/locator_hit_rates.json")

_FORMAT_VERSION = 1


@dataclass
class SourceStat:
    hits: int = 0
    samples: int = 0

    @property
    def hit_rate(self) -> float:
        return self.hits / self.samples if self.samples else 0.0

    def to_dict(self) -> dict[str, int]:
        return {"hits": self.hits, "samples": self.samples}


@dataclass
class EvolveCache:
    """命中率缓存的读写与重排决策。"""

    path: Path | None = None
    enabled: bool = True
    min_samples: int = 3
    # chain_key -> alias -> SourceStat
    chains: dict[str, dict[str, SourceStat]] = field(default_factory=dict)

    # ------------------------------------------------------------------ 读写

    def load(self) -> EvolveCache:
        if self.path is None or not self.path.is_file():
            return self
        try:
            payload: Any = json.loads(self.path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            # 缓存坏了不该影响执行：丢弃重来
            self.chains = {}
            return self
        if not isinstance(payload, dict) or payload.get("version") != _FORMAT_VERSION:
            self.chains = {}
            return self
        chains: dict[str, dict[str, SourceStat]] = {}
        for chain_key, aliases in (payload.get("chains") or {}).items():
            if not isinstance(aliases, dict):
                continue
            chains[chain_key] = {
                alias: SourceStat(hits=int(stat.get("hits", 0)), samples=int(stat.get("samples", 0)))
                for alias, stat in aliases.items()
                if isinstance(stat, dict)
            }
        self.chains = chains
        return self

    def save(self) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": _FORMAT_VERSION,
            "min_samples": self.min_samples,
            "chains": {
                chain_key: {alias: stat.to_dict() for alias, stat in aliases.items()}
                for chain_key, aliases in sorted(self.chains.items())
            },
        }
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    # ------------------------------------------------------------------ 记录

    @staticmethod
    def chain_key(aliases: Sequence[str]) -> str:
        """一条链的稳定标识（对源集合取序无关的拼接）。"""
        return " + ".join(sorted(aliases))

    def record(self, chain_key: str, alias: str, hit: bool) -> SourceStat:
        stat = self.chains.setdefault(chain_key, {}).setdefault(alias, SourceStat())
        stat.samples += 1
        if hit:
            stat.hits += 1
        return stat

    def record_miss(self, chain_key: str, aliases: Sequence[str]) -> None:
        for alias in aliases:
            self.record(chain_key, alias, hit=False)

    def stat(self, chain_key: str, alias: str) -> SourceStat:
        return self.chains.get(chain_key, {}).get(alias, SourceStat())

    # ------------------------------------------------------------------ 重排

    def order(self, chain_key: str, aliases: Sequence[str]) -> tuple[list[str], bool]:
        """按历史命中率给出尝试顺序。

        Returns:
            ``(顺序, 是否启用了重排)``。样本不足或源少于 2 条时原样返回。
        """
        original = list(aliases)
        if not self.enabled or len(original) < 2:
            return original, False
        stats = self.chains.get(chain_key, {})
        if not stats or max((stat.samples for stat in stats.values()), default=0) < self.min_samples:
            return original, False
        indexed = {alias: position for position, alias in enumerate(original)}
        ordered = sorted(
            original,
            key=lambda alias: (
                -stats.get(alias, SourceStat()).hit_rate,
                -stats.get(alias, SourceStat()).samples,
                indexed[alias],
            ),
        )
        return ordered, True
