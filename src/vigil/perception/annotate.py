"""截图标注：把命中的候选框画到图上，作为断言失败时的证据。

依赖 Pillow（随 uiautomator2 一起装）；不可用时返回原图并记 warning——
证据可以降级，但不能悄悄丢。
"""

from __future__ import annotations

import io
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from vigil.perception.types import BBox, Element

__all__ = ["AnnotateResult", "annotate", "annotate_elements"]


@dataclass
class AnnotateResult:
    png: bytes
    boxes_drawn: int = 0
    warnings: list[str] = field(default_factory=list)


def _default_label(item: object) -> str:
    element = item if isinstance(item, Element) else None
    if element is not None:
        return element.text or element.rid or element.desc
    text = getattr(item, "text", "")
    return str(text)


def _default_box(item: object) -> BBox:
    box = getattr(item, "bbox", None)
    if not isinstance(box, BBox):
        raise TypeError(f"无法从 {type(item).__name__} 取 bbox")
    return box


def annotate(
    png: bytes,
    targets: Sequence[object],
    *,
    box_of: Callable[[object], BBox] = _default_box,
    label_of: Callable[[object], str] = _default_label,
    color: tuple[int, int, int] = (214, 48, 48),
    width: int = 3,
    draw_labels: bool = True,
) -> AnnotateResult:
    """把 ``targets`` 的包围盒画到截图上。"""
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return AnnotateResult(
            png=png,
            warnings=["未安装 Pillow，无法在截图上标注命中框：证据降级为原图"],
        )

    image = Image.open(io.BytesIO(png)).convert("RGB")
    draw = ImageDraw.Draw(image)
    drawn = 0
    for item in targets:
        try:
            box = box_of(item)
        except TypeError:
            continue
        if not box.is_valid():
            continue
        draw.rectangle([box.x1, box.y1, box.x2, box.y2], outline=color, width=width)
        drawn += 1
        if draw_labels:
            label = label_of(item)
            if label:
                draw.text((box.x1, max(0, box.y1 - 14)), label, fill=color)

    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return AnnotateResult(png=buffer.getvalue(), boxes_drawn=drawn)


def annotate_elements(
    png: bytes, elements: Sequence[Element], *, only: str | None = None, **kwargs: object
) -> AnnotateResult:
    """标注元素；``only`` 给证据源别名时只标注该来源。"""
    targets: Sequence[object] = (
        [item for item in elements if item.source == only] if only else elements
    )
    return annotate(png, targets, **kwargs)  # type: ignore[arg-type]
