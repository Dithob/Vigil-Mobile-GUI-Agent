"""UI 树（``dump hierarchy``）解析。

UI 树是 L1 证据源的原料。解析必须**容错且可解释**：
- 空串 → 明确记 warning（"抓取失败"与"页面确实没有可解析节点"在表现上完全一样，
  参考原型在这里是静默返回空，导致排查时容易误判；Vigil 把两者的差别记下来）；
- 含非法控制字符（真机 dump 偶发）→ 清洗后重试，并记 warning；
- 解析失败 → 返回空节点 + 错误摘要，不抛异常（不让一个坏 XML 打死整条用例）。
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

from vigil.perception.types import BBox, Element

__all__ = ["XmlParseResult", "parse_bounds", "parse_hierarchy"]

_BOUNDS_PATTERN = re.compile(r"\[\s*(-?\d+)\s*,\s*(-?\d+)\s*\]\s*\[\s*(-?\d+)\s*,\s*(-?\d+)\s*\]")

# XML 1.0 不允许的控制字符，真机 dump 里偶尔出现
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


@dataclass
class XmlParseResult:
    """一次 UI 树解析的结果。"""

    nodes: list[Element] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    root_tag: str = ""
    parse_error: str = ""

    @property
    def parsed(self) -> bool:
        """是否成功解析出了 XML 结构（与"节点数为 0"区分开）。"""
        return self.parse_error == "" and bool(self.root_tag)


def parse_bounds(raw: str | None) -> BBox | None:
    """解析 ``[x1,y1][x2,y2]``。缺失或格式不符返回 ``None``。"""
    if not raw:
        return None
    match = _BOUNDS_PATTERN.search(raw)
    if match is None:
        return None
    x1, y1, x2, y2 = (int(group) for group in match.groups())
    return BBox(x1, y1, x2, y2)


def _flag(raw: str | None) -> bool:
    return (raw or "").strip().lower() == "true"


def _int(raw: str | None, default: int = -1) -> int:
    try:
        return int(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default


def parse_hierarchy(
    xml_text: str | None, *, width: int | None = None, height: int | None = None
) -> XmlParseResult:
    """把 UI 树 XML 解析成 ``Element`` 列表。

    Args:
        xml_text: 驱动返回的 XML。空串 / ``None`` 表示没抓到。
        width / height: 当前屏幕尺寸；给出时会用来判定元素的可见性。
    """
    result = XmlParseResult()
    if xml_text is None or xml_text.strip() == "":
        result.warnings.append(
            "UI 树为空串：可能是抓取失败（超时/权限），也可能是页面确实没有可解析节点，"
            "无法区分——需要结合截图与驱动 warning 判断"
        )
        return result

    cleaned = _CONTROL_CHARS.sub("", xml_text)
    if cleaned != xml_text:
        result.warnings.append("UI 树含非法控制字符，已清洗后解析")

    try:
        root = ET.fromstring(cleaned)
    except ET.ParseError as exc:
        result.parse_error = f"{exc.__class__.__name__}: {exc}"
        result.warnings.append(f"UI 树解析失败（已按空树处理）：{result.parse_error}")
        return result

    result.root_tag = root.tag
    screen_box = BBox(0, 0, width, height) if width and height else None

    for position, node in enumerate(root.iter()):
        if node is root:
            continue  # <hierarchy> / <hierarchy rotation="0"> 本身不是元素
        bbox = parse_bounds(node.get("bounds"))
        if bbox is None:
            continue  # 没有 bounds 的节点无法定位，直接跳过（不占位次）
        visible = bbox.is_valid() and (screen_box is None or bbox.is_within(screen_box))
        result.nodes.append(
            Element(
                bbox=bbox,
                text=node.get("text") or "",
                rid=node.get("resource-id") or "",
                desc=node.get("content-desc") or "",
                cls=node.get("class") or "",
                clickable=_flag(node.get("clickable")),
                enabled=_flag(node.get("enabled")) if node.get("enabled") is not None else True,
                visible=visible,
                index=position,
            )
        )

    if not result.nodes:
        result.warnings.append("UI 树解析成功但得到 0 个带 bounds 的节点（空页面或层级未展开）")
    return result
