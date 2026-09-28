"""定位层的对外类型：证据源声明与解析结果。

**这是全项目最重要的一个契约**：``LocatorSource`` 可序列化，因此同一份定位策略既能写在
``case.py`` 里（``ctx.tap(Locator().or_xml(rid=...).or_text(r"登录"))``），
也能作为 MCP 工具的入参由 Agent 传来——内核不区分调用方。

五级证据源（与参考原型一致）：
| 层 | 含义 |
| --- | --- |
| L0 | 非定位动作（输入、按键、滑动、schema 跳转） |
| L1 | UI 树结构属性匹配（resource-id / text / content-desc / class） |
| L2 | OCR 文本正则 |
| L3 | 视觉定位（模板匹配 与 视觉语义定位 并列） |
| L4 | 直接传入已物化的元素 |
| L5 | 裸像素坐标兜底 |

铁律：**框架不做隐式降级**。L1 到 L3 的降级必须由用例自己用 ``or_*`` 串出来——
只有作者知道"找不到这个按钮时，退到图标识别是不是可接受的"。
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel

from vigil.perception.types import BBox, Element

__all__ = [
    "LEVEL_LABELS",
    "LEVEL_ORDER",
    "LocatorResult",
    "LocatorSource",
    "SourceKind",
    "level_of_kind",
]

SourceKind = Literal["xml", "text", "ocr", "template", "vlm", "point"]

LEVEL_ORDER = ("L0", "L1", "L2", "L3", "L4", "L5")

LEVEL_LABELS: dict[str, str] = {
    "L0": "非定位动作",
    "L1": "UI 树结构属性",
    "L2": "OCR 文本正则",
    "L3": "视觉定位（模板 / 视觉语义）",
    "L4": "已物化元素",
    "L5": "裸像素坐标兜底",
}

_KIND_LEVEL: dict[str, str] = {
    "xml": "L1",
    "text": "L2",
    "ocr": "L2",
    "template": "L3",
    "vlm": "L3",
    "point": "L5",
}


def level_of_kind(kind: str) -> str:
    return _KIND_LEVEL.get(kind, "L0")


class LocatorSource(BaseModel):
    """一条证据源声明。"""

    kind: SourceKind
    # L1：UI 树属性
    rid: str | None = None
    text: str | None = None
    desc: str | None = None
    cls: str | None = None
    exact: bool = False
    # L2：OCR 正则
    pattern: str | None = None
    # L3：模板名 / 视觉提示词
    name: str | None = None
    threshold: float = 0.6
    prompt: str | None = None
    # L5：裸像素坐标（必须显式写，lint 会拦；仅作最后兜底）
    point: tuple[int, int] | None = None

    @property
    def level(self) -> str:
        return level_of_kind(self.kind)

    @property
    def alias(self) -> str:
        """证据源别名——用于报告、行内追踪与命中率缓存的键。"""
        if self.kind == "xml":
            parts = [
                f"{key}={value}"
                for key, value in (
                    ("rid", self.rid),
                    ("text", self.text),
                    ("desc", self.desc),
                    ("cls", self.cls),
                )
                if value
            ]
            if self.exact:
                parts.append("exact")
            return f"L1:xml:{','.join(parts) or '(空条件)'}"
        if self.kind in {"text", "ocr"}:
            return f"L2:ocr:{self.pattern}"
        if self.kind == "template":
            return f"L3:template:{self.name}@{self.threshold:g}"
        if self.kind == "vlm":
            return f"L3:vlm:{self.prompt}"
        if self.kind == "point":
            x, y = self.point or (0, 0)
            return f"L5:point:({x},{y})"
        return f"L0:{self.kind}"  # pragma: no cover - Literal 已限定

    def describe(self) -> str:
        """一行中文描述，写进报告给人看。"""
        if self.kind == "xml":
            conditions = ", ".join(
                f"{label}={value!r}"
                for label, value in (
                    ("resource-id", self.rid),
                    ("text", self.text),
                    ("content-desc", self.desc),
                    ("class", self.cls),
                )
                if value
            )
            return f"[L1] UI 树属性匹配（{conditions or '无条件下取首个可见节点'}）"
        if self.kind in {"text", "ocr"}:
            return f"[L2] OCR 文本正则 {self.pattern!r}"
        if self.kind == "template":
            return f"[L3] 模板匹配 {self.name!r}（阈值 {self.threshold:g}）"
        if self.kind == "vlm":
            return f"[L3] 视觉语义定位（提示词 {self.prompt!r}）"
        if self.kind == "point":
            return f"[L5] 裸像素坐标 {self.point}"
        return f"[L0] {self.kind}"  # pragma: no cover


class LocatorResult(BaseModel):
    """一次链式解析的结果。"""

    model_config = {"arbitrary_types_allowed": True}

    element: Element | None = None
    # 第几个源命中（按实际尝试顺序计数）；None 表示全 miss
    matched_index: int | None = None
    tried: list[str] = []
    level: str | None = None
    chain_key: str = ""
    # 本次是否启用了自进化的重排
    evolved: bool = False
    region_1000: tuple[int, int, int, int] | None = None

    @property
    def hit(self) -> bool:
        return self.element is not None

    def bbox_1000(self, screen_width: int, screen_height: int) -> tuple[int, int, int, int] | None:
        if self.element is None:
            return None
        return self.element.bbox.to_1000(screen_width, screen_height)

    def to_dict(self, screen_width: int | None = None, screen_height: int | None = None) -> dict[str, Any]:
        element = self.element
        payload: dict[str, Any] = {
            "hit": self.hit,
            "level": self.level,
            "matched_index": self.matched_index,
            "tried": list(self.tried),
            "chain_key": self.chain_key,
            "evolved": self.evolved,
            "region_1000": list(self.region_1000) if self.region_1000 else None,
            # 字段恒存在（miss 时为 None），下游不必做 key 判空
            "element": None,
        }
        if element is not None:
            payload["element"] = {
                "text": element.text,
                "rid": element.rid,
                "desc": element.desc,
                "cls": element.cls,
                "source": element.source,
                "score": element.score,
                "bbox_px": [element.bbox.x1, element.bbox.y1, element.bbox.x2, element.bbox.y2],
                "center_px": list(element.center),
            }
            if screen_width and screen_height:
                payload["element"]["bbox_1000"] = list(
                    element.bbox.to_1000(screen_width, screen_height)
                )
        return payload

    def describe(self) -> str:
        """给报告用的一句话结论。"""
        if self.element is None:
            return f"全 miss（尝试过 {len(self.tried)} 个证据源：{' → '.join(self.tried)}）"
        return (
            f"命中 {self.level}（第 {self.matched_index} 个源：{self.element.source}）"
            f"→ {self.element.label()}"
        )


def bbox_or_none(*values: int | None) -> BBox | None:
    """构造 BBox 的小工具：任一为 None 就返回 None。"""
    if any(value is None for value in values):
        return None
    return BBox(*values)  # type: ignore[arg-type]
