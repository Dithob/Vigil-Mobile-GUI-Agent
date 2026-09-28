"""感知层的公共类型：几何、目标、识别结果。

坐标约定（全项目统一）：
- **内部一律用像素**（``BBox`` 的四个分量都是 px），便于与驱动、UI 树直接对齐；
- **对外一律用 0–1000 归一化**（MCP 工具出参、lint 规则、用例里的 region 写法），
  换算用 ``BBox.to_1000`` / ``BBox.from_1000``。
  这样换机型、换分辨率不会让用例里的数字失效。
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TypeVar

__all__ = [
    "NORMALIZED",
    "BBox",
    "Element",
    "IconHit",
    "OcrLine",
    "TemplateHit",
    "sort_reading_order",
]

# 归一化坐标系边长
NORMALIZED = 1000

T = TypeVar("T")


@dataclass(frozen=True)
class BBox:
    """像素包围盒，左上闭、右下开的矩形。"""

    x1: int
    y1: int
    x2: int
    y2: int

    @property
    def width(self) -> int:
        return max(0, self.x2 - self.x1)

    @property
    def height(self) -> int:
        return max(0, self.y2 - self.y1)

    @property
    def area(self) -> int:
        return self.width * self.height

    @property
    def center(self) -> tuple[int, int]:
        return (self.x1 + self.x2) // 2, (self.y1 + self.y2) // 2

    @property
    def px_tuple(self) -> tuple[int, int, int, int]:
        """像素写法，供日志与人读。**要归一化请用 ``to_1000``（需要屏幕尺寸）。**"""
        return (self.x1, self.y1, self.x2, self.y2)

    def to_1000(self, screen_width: int, screen_height: int) -> tuple[int, int, int, int]:
        """换算成 0–1000 归一化坐标（四舍五入到整数）。"""
        if screen_width <= 0 or screen_height <= 0:
            raise ValueError(f"屏幕尺寸必须为正：{screen_width}x{screen_height}")
        ratio_x = NORMALIZED / screen_width
        ratio_y = NORMALIZED / screen_height
        return (
            round(self.x1 * ratio_x),
            round(self.y1 * ratio_y),
            round(self.x2 * ratio_x),
            round(self.y2 * ratio_y),
        )

    @classmethod
    def from_1000(
        cls, x1: int, y1: int, x2: int, y2: int, screen_width: int, screen_height: int
    ) -> BBox:
        """把 0–1000 归一化坐标还原成当前屏幕的像素坐标。"""
        if screen_width <= 0 or screen_height <= 0:
            raise ValueError(f"屏幕尺寸必须为正：{screen_width}x{screen_height}")
        scale_x = screen_width / NORMALIZED
        scale_y = screen_height / NORMALIZED
        return cls(
            round(x1 * scale_x),
            round(y1 * scale_y),
            round(x2 * scale_x),
            round(y2 * scale_y),
        )

    def intersection(self, other: BBox) -> BBox:
        return BBox(
            max(self.x1, other.x1),
            max(self.y1, other.y1),
            min(self.x2, other.x2),
            min(self.y2, other.y2),
        )

    def intersection_area(self, other: BBox) -> int:
        inter = self.intersection(other)
        return inter.area if inter.width > 0 and inter.height > 0 else 0

    def overlaps(self, other: BBox) -> bool:
        """只要有任意交叠就算命中。

        ⚠️ 这是**刻意保留的宽松语义**（与参考原型一致）：想用区域把候选严格限制在框内是
        做不到的。需要严格包含时请显式判断 ``intersection_area == candidate.area``。
        """
        return self.intersection_area(other) > 0

    def contains_point(self, x: int, y: int) -> bool:
        return self.x1 <= x < self.x2 and self.y1 <= y < self.y2

    def is_within(self, outer: BBox) -> bool:
        return self.x1 >= outer.x1 and self.y1 >= outer.y1 and self.x2 <= outer.x2 and self.y2 <= outer.y2

    def is_valid(self) -> bool:
        return self.width > 0 and self.height > 0


@dataclass(frozen=True)
class Element:
    """一个可操作/可断言的目标。

    ``source`` 与 ``level`` 记录**它是被哪一级证据源找到的**，会一路透传到执行记录与报告，
    这是"定位失败时能说清为什么"的前提。
    """

    bbox: BBox
    text: str = ""
    rid: str = ""
    desc: str = ""
    cls: str = ""
    clickable: bool = False
    enabled: bool = True
    visible: bool = True
    source: str = ""
    level: str = ""
    score: float = 1.0
    # UI 树里的节点序号（非 UI 树来源时为 -1）
    index: int = -1

    @property
    def center(self) -> tuple[int, int]:
        return self.bbox.center

    def with_source(self, source: str, level: str, *, score: float | None = None) -> Element:
        """打上证据源标记（不可变对象，返回新实例）。"""
        return Element(
            bbox=self.bbox,
            text=self.text,
            rid=self.rid,
            desc=self.desc,
            cls=self.cls,
            clickable=self.clickable,
            enabled=self.enabled,
            visible=self.visible,
            source=source,
            level=level,
            score=self.score if score is None else score,
            index=self.index,
        )

    def label(self) -> str:
        """给报告用的一行人话描述。"""
        bits = [self.text or self.desc or self.rid or self.cls or "未知元素"]
        if self.rid:
            bits.append(f"rid={self.rid}")
        bits.append(f"@ px{self.bbox.px_tuple}")
        return " ".join(bits)


@dataclass(frozen=True)
class OcrLine:
    """OCR 识别出的一行文字。"""

    text: str
    bbox: BBox
    confidence: float = 1.0
    level: str = "L2"


@dataclass(frozen=True)
class TemplateHit:
    """模板匹配的一次命中。"""

    name: str
    bbox: BBox
    score: float
    level: str = "L3"


@dataclass(frozen=True)
class IconHit:
    """图标检测的一次命中。"""

    label: str
    bbox: BBox
    score: float = 1.0
    level: str = "L3"


def sort_reading_order(
    items: Sequence[T],
    *,
    bbox_of: Callable[[T], BBox] = lambda item: item.bbox,  # type: ignore[attr-defined]
    line_tolerance: int = 12,
) -> list[T]:
    """按阅读顺序（自上而下、同行自左向右）排序。

    判同行的依据是行中心 y 的差值在 ``line_tolerance`` 以内——UI 上的同一行文字
    往往有几像素的基线差，纯按 y 排序会把它们打乱。
    """
    if not items:
        return []
    keyed = sorted(items, key=lambda item: (bbox_of(item).center[1], bbox_of(item).center[0]))
    rows: list[list[T]] = []
    row_centers: list[int] = []
    for item in keyed:
        y_center = bbox_of(item).center[1]
        if rows and abs(y_center - row_centers[-1]) <= line_tolerance:
            rows[-1].append(item)
        else:
            rows.append([item])
            row_centers.append(y_center)
    ordered: list[T] = []
    for row in rows:
        ordered.extend(sorted(row, key=lambda item: bbox_of(item).center[0]))
    return ordered
