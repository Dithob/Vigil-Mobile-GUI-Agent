"""链式解析：按顺序逐源尝试，第一个命中即采用。

三件事在这里落地：
1. **顺序**：默认按作者写的顺序；若自进化缓存里样本足够，按历史命中率重排；
2. **判定**：第一个命中的源即结果，**不做隐式降级**——顺序就是作者声明的降级意图；
3. **留痕**：记录命中位次与"尝试过哪些源"，全 miss 时把尝试链完整写进追踪器，
   这样报告能说清"是先试了结构和文字才走到视觉定位"。
"""

from __future__ import annotations

from collections.abc import Sequence

from vigil.locator.evolve import EvolveCache
from vigil.locator.sources import resolve_source
from vigil.locator.tracker import StrategyTracker
from vigil.locator.tracker import current as current_tracker
from vigil.locator.types import LocatorResult, LocatorSource
from vigil.perception.screen import Screen
from vigil.perception.types import BBox, Element

__all__ = ["chain_key_of", "resolve_chain"]


def chain_key_of(aliases: Sequence[str]) -> str:
    return EvolveCache.chain_key(aliases)


def resolve_chain(
    sources: Sequence[LocatorSource],
    screen: Screen,
    *,
    region_1000: tuple[int, int, int, int] | None = None,
    visible_only: bool = False,
    pinned: Element | None = None,
    tracker: StrategyTracker | None = None,
    evolve: EvolveCache | None = None,
) -> LocatorResult:
    """解析一条证据源链。

    Args:
        sources: 证据源声明，顺序即尝试顺序（也是降级顺序）。
        screen: 当前屏。
        region_1000: 区域限定，0–1000 归一化；会在解析时按当前屏幕换算成像素。
        visible_only: 只接受"可见"的候选。
        pinned: L4——直接给定已物化元素，命中即返回，不再看证据源。
        tracker / evolve: 不传则用全局激活的追踪器 / 不做自进化。
    """
    active_tracker = tracker if tracker is not None else current_tracker()

    if pinned is not None:
        pinned_element = pinned.with_source("L4:pinned", "L4")
        if active_tracker is not None:
            active_tracker.record_hit(
                chain_key="L4:pinned",
                alias="L4:pinned",
                level="L4",
                position=0,
                bbox=pinned_element.bbox,
                screen_label=screen.label,
            )
        return LocatorResult(
            element=pinned_element,
            matched_index=0,
            tried=["L4:pinned"],
            level="L4",
            chain_key="L4:pinned",
            region_1000=region_1000,
        )

    aliases = [source.alias for source in sources]
    chain_key = chain_key_of(aliases)
    order = list(range(len(sources)))
    evolved = False
    if evolve is not None and aliases:
        ordered_aliases, evolved = evolve.order(chain_key, aliases)
        order = [aliases.index(alias) for alias in ordered_aliases]

    region_px: BBox | None = None
    if region_1000 is not None:
        region_px = BBox.from_1000(*region_1000, screen.width, screen.height)

    tried: list[str] = []
    for position, index in enumerate(order):
        source = sources[index]
        tried.append(source.alias)
        element = resolve_source(
            source, screen, region=region_px, visible_only=visible_only
        )
        if element is None:
            # 每个"试过但没命中"的源都要记一次样本，否则它永远不会被降权
            if evolve is not None:
                evolve.record(chain_key, source.alias, hit=False)
            continue
        resolved = element.with_source(source.alias, source.level)
        if active_tracker is not None:
            active_tracker.record_hit(
                chain_key=chain_key,
                alias=source.alias,
                level=source.level,
                position=position,
                bbox=resolved.bbox,
                screen_label=screen.label,
                confidence=resolved.score,
            )
        if evolve is not None:
            evolve.record(chain_key, source.alias, hit=True)
        return LocatorResult(
            element=resolved,
            matched_index=position,
            tried=tried,
            level=source.level,
            chain_key=chain_key,
            evolved=evolved,
            region_1000=region_1000,
        )

    if active_tracker is not None:
        active_tracker.record_miss(chain_key=chain_key, tried=tried, screen_label=screen.label)
    return LocatorResult(
        element=None,
        matched_index=None,
        tried=tried,
        level=None,
        chain_key=chain_key,
        evolved=evolved,
        region_1000=region_1000,
    )
