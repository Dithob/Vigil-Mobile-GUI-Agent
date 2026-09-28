"""证据源实现：把 ``LocatorSource`` 声明变成屏幕上的一个 ``Element``。

每一类源都返回「首个命中」或 ``None``，**不做跨源兜底**——跨源顺序由链决定（``resolve.py``）。

排序口径（与参考原型一致，逐源不同）：
- L1 XML：先按可见性过滤，再按包围盒**面积降序**（大容器在前，符合"点在容器里"的直觉）；
- L2 OCR：按**阅读顺序**取第一个命中的行，不额外打分；
- L3 模板：按**分数降序**；
- L3 视觉 / L5 坐标：由后端或作者直接给定，无排序问题。

区域过滤用「有任意交叠即保留」，语义比直觉宽松——这一点在 ``BBox.overlaps`` 里有显式说明。
"""

from __future__ import annotations

import re
from collections.abc import Callable

from vigil.locator.types import LocatorSource
from vigil.perception.screen import Screen
from vigil.perception.types import BBox, Element

__all__ = ["SOURCE_RESOLVERS", "resolve_source"]


def _in_region(bbox: BBox, region: BBox | None) -> bool:
    return region is None or bbox.overlaps(region)


def _visible(bbox: BBox, screen: Screen, *, visible_only: bool) -> bool:
    if not visible_only:
        return bbox.is_valid()
    screen_box = BBox(0, 0, screen.width, screen.height)
    return bbox.is_valid() and bbox.is_within(screen_box)


def _match_text(candidate: str, expected: str, *, exact: bool) -> bool:
    if exact:
        return candidate == expected
    return expected in candidate


def _resolve_xml(
    source: LocatorSource, screen: Screen, region: BBox | None, visible_only: bool
) -> Element | None:
    def matches(node: Element) -> bool:
        if source.rid and source.rid != node.rid:
            return False
        if source.text and not _match_text(node.text, source.text, exact=source.exact):
            return False
        if source.desc and not _match_text(node.desc, source.desc, exact=source.exact):
            return False
        return not (source.cls and source.cls not in node.cls)

    candidates = [
        node
        for node in screen.nodes
        if matches(node)
        and (not visible_only or node.visible)
        and _in_region(node.bbox, region)
        and _visible(node.bbox, screen, visible_only=visible_only)
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda node: node.bbox.area)


def _resolve_ocr(
    source: LocatorSource, screen: Screen, region: BBox | None, visible_only: bool
) -> Element | None:
    pattern = source.pattern or source.text or ""
    if not pattern:
        return None
    try:
        compiled = re.compile(pattern)
    except re.error:
        return None
    for line in screen.ocr_lines:  # 已按阅读顺序排列
        if not _in_region(line.bbox, region):
            continue
        if not _visible(line.bbox, screen, visible_only=visible_only):
            continue
        if compiled.search(line.text):
            return Element(
                bbox=line.bbox,
                text=line.text,
                source="ocr",
                level="L2",
                score=line.confidence,
            )
    return None


def _resolve_template(
    source: LocatorSource, screen: Screen, region: BBox | None, visible_only: bool
) -> Element | None:
    if not source.name:
        return None
    hits = [
        hit
        for hit in screen.template_hits(source.name, source.threshold)
        if _in_region(hit.bbox, region) and _visible(hit.bbox, screen, visible_only=visible_only)
    ]
    if not hits:
        return None
    best = max(hits, key=lambda hit: hit.score)
    return Element(
        bbox=best.bbox,
        text=source.name,
        desc=source.name,
        source=f"template:{source.name}",
        level="L3",
        score=best.score,
    )


def _resolve_vlm(
    source: LocatorSource, screen: Screen, region: BBox | None, visible_only: bool
) -> Element | None:
    visual = screen.backends.visual
    if visual is None or not source.prompt:
        return None
    locate: Callable[..., Element | None] = visual.locate  # type: ignore[attr-defined]
    element = locate(screen.png, source.prompt, region=region)
    if element is None:
        return None
    if visible_only and not _visible(element.bbox, screen, visible_only=visible_only):
        return None
    return element


def _resolve_point(
    source: LocatorSource, screen: Screen, region: BBox | None, visible_only: bool
) -> Element | None:
    if source.point is None:
        return None
    x, y = source.point
    if region is not None and not region.contains_point(x, y):
        return None
    point_box = BBox(x, y, x + 1, y + 1)
    if not _visible(point_box, screen, visible_only=False):
        return None
    return Element(bbox=point_box, text="(裸坐标)", source="point", level="L5", score=0.1)


SOURCE_RESOLVERS: dict[str, Callable[[LocatorSource, Screen, BBox | None, bool], Element | None]] = {
    "xml": _resolve_xml,
    "text": _resolve_ocr,
    "ocr": _resolve_ocr,
    "template": _resolve_template,
    "vlm": _resolve_vlm,
    "point": _resolve_point,
}


def resolve_source(
    source: LocatorSource, screen: Screen, *, region: BBox | None = None, visible_only: bool = False
) -> Element | None:
    """解析单条证据源。"""
    resolver = SOURCE_RESOLVERS.get(source.kind)
    if resolver is None:  # pragma: no cover - Literal 已限定
        return None
    return resolver(source, screen, region, visible_only)
