"""``Locator``：不可变的链式定位构造器。

```python
locator = Locator().or_xml(rid="com.vendor.app:id/login").or_text(r"登录").or_point(540, 1800)
result = locator.resolve(screen)
```

每个 ``or_*`` 都返回**新的不可变对象**，因此一条链可以被安全复用与共享
（参考原型同样如此，原因是不变对象让"推荐顺序被自进化改了"这类副作用只发生在解析时，
不会串改调用方手里的对象）。

``region`` 用 0–1000 归一化写，解析时按当前屏幕换算——换机型不会让坐标失效。
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Self

from vigil.locator.evolve import EvolveCache
from vigil.locator.resolve import resolve_chain
from vigil.locator.tracker import StrategyTracker
from vigil.locator.types import LocatorResult, LocatorSource
from vigil.perception.screen import Screen
from vigil.perception.types import Element

__all__ = ["Locator"]


@dataclass(frozen=True)
class Locator:
    """一条证据源链。"""

    sources: tuple[LocatorSource, ...] = ()
    region_1000: tuple[int, int, int, int] | None = None
    visible_only: bool = False
    pinned: Element | None = None
    tracker: StrategyTracker | None = None
    evolve: EvolveCache | None = None

    # ------------------------------------------------------------------ 构造

    @classmethod
    def of(cls, element: Element, **kwargs: object) -> Locator:
        """L4：直接用一个已物化的元素。"""
        return cls(pinned=element, **kwargs)  # type: ignore[arg-type]

    @classmethod
    def at(cls, x: int, y: int, **kwargs: object) -> Locator:
        """L5：裸像素坐标兜底。

        这是**显式兜底**，不是默认路径——用例里出现裸坐标会被 lint 拦下并提示补注释。
        """
        return cls(sources=(LocatorSource(kind="point", point=(x, y)),), **kwargs)  # type: ignore[arg-type]

    # ------------------------------------------------------------------ 追加证据源

    def _append(self, source: LocatorSource) -> Self:
        return replace(self, sources=(*self.sources, source))

    def or_xml(
        self,
        *,
        rid: str | None = None,
        text: str | None = None,
        desc: str | None = None,
        cls: str | None = None,
        exact: bool = False,
    ) -> Self:
        """L1：按 UI 树的结构属性匹配。"""
        return self._append(
            LocatorSource(kind="xml", rid=rid, text=text, desc=desc, cls=cls, exact=exact)
        )

    def or_ocr(self, pattern: str) -> Self:
        """L2：按 OCR 文本正则匹配。"""
        return self._append(LocatorSource(kind="ocr", pattern=pattern))

    def or_text(self, pattern: str) -> Self:
        """``or_ocr`` 的别名——用例里更常写 ``or_text``。"""
        return self.or_ocr(pattern)

    def or_template(self, name: str, threshold: float = 0.6) -> Self:
        """L3：模板匹配。"""
        return self._append(LocatorSource(kind="template", name=name, threshold=threshold))

    def or_vlm(self, prompt: str) -> Self:
        """L3：视觉语义定位。"""
        return self._append(LocatorSource(kind="vlm", prompt=prompt))

    def or_point(self, x: int, y: int) -> Self:
        """L5：裸像素坐标。"""
        return self._append(LocatorSource(kind="point", point=(x, y)))

    # ------------------------------------------------------------------ 修饰

    def in_region_normalized_1000(self, x1: int, y1: int, x2: int, y2: int) -> Self:
        """限定区域。**推荐且唯一推荐的区域写法**（绝对像素会随分辨率失效）。"""
        return replace(self, region_1000=(x1, y1, x2, y2))

    def require_visible(self) -> Self:
        """只接受可见候选。"""
        return replace(self, visible_only=True)

    def with_tracker(self, tracker: StrategyTracker | None) -> Self:
        return replace(self, tracker=tracker)

    def with_evolve(self, evolve: EvolveCache | None) -> Self:
        return replace(self, evolve=evolve)

    # ------------------------------------------------------------------ 解析

    def resolve(self, screen: Screen) -> LocatorResult:
        """按链顺序解析，返回带追踪信息的结果。"""
        return resolve_chain(
            self.sources,
            screen,
            region_1000=self.region_1000,
            visible_only=self.visible_only,
            pinned=self.pinned,
            tracker=self.tracker,
            evolve=self.evolve,
        )

    def find(self, screen: Screen) -> Element | None:
        """只要结果，不要追踪细节。"""
        return self.resolve(screen).element

    def explain(self) -> list[str]:
        """人类可读的策略说明，可直接写进用例的定位策略摘要。"""
        lines = [source.describe() for source in self.sources]
        if self.pinned is not None:
            lines.append("[L4] 使用已物化元素")
        if self.region_1000:
            lines.append(f"区域限定（0-1000）：{self.region_1000}")
        if self.visible_only:
            lines.append("只接受可见候选")
        return lines

    # ------------------------------------------------------------------ 杂项

    def __len__(self) -> int:
        return len(self.sources) + (1 if self.pinned is not None else 0)

    def __bool__(self) -> bool:
        return bool(self.sources) or self.pinned is not None

    @property
    def aliases(self) -> list[str]:
        return [source.alias for source in self.sources]

    def chain_key(self) -> str:
        return EvolveCache.chain_key(self.aliases)

    def levels(self) -> list[str]:
        return [source.level for source in self.sources]
