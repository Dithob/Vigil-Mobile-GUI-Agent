"""``Screen``：一次采集的结果，惰性解析。

「一次采集」= 截图 + （可选）UI 树。分辨率、节点、OCR 行、图标、模板命中、页面指纹
**全部首次访问才计算并缓存**——采集时只做最必要的驱动调用，避免为用不到的信息付代价。

与参考原型刻意不同的一点：UI 树为空时，``Screen`` 会**明确记一条 warning**，
让报告能区分"抓取失败"与"页面确实没有可解析节点"。
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence

from vigil.device.png import png_size
from vigil.perception.backends import Backends, select_backends
from vigil.perception.types import Element, IconHit, OcrLine, TemplateHit, sort_reading_order
from vigil.perception.xml import XmlParseResult, parse_hierarchy

__all__ = ["Screen"]

_INTER_TAG_SPACE = re.compile(r">\s+<")


class Screen:
    """一屏的原始素材（截图字节 + UI 树字符串）与惰性解析结果。"""

    def __init__(
        self,
        png: bytes,
        xml: str | None = None,
        *,
        backends: Backends | None = None,
        label: str = "",
    ) -> None:
        self._png = png
        self._xml = xml
        self._backends = backends if backends is not None else select_backends(prefer_real=False)
        self.label = label
        self.warnings: list[str] = list(self._backends.warnings)
        if xml is None or xml.strip() == "":
            self.warnings.append(
                "本屏没有可用的 UI 树：L1（结构属性）证据源将全部落空，只能依赖 L2/L3/L5"
            )

        self._size: tuple[int, int] | None = None
        self._xml_result: XmlParseResult | None = None
        self._ocr_lines: list[OcrLine] | None = None
        self._icons: list[IconHit] | None = None
        self._templates: dict[tuple[str, float], list[TemplateHit]] = {}
        self._fingerprint: str | None = None
        self._fingerprint_kind: str = ""

    # ------------------------------------------------------------------ 原始素材

    @property
    def png(self) -> bytes:
        return self._png

    @property
    def xml(self) -> str | None:
        return self._xml

    @property
    def backends(self) -> Backends:
        return self._backends

    # ------------------------------------------------------------------ 惰性解析

    @property
    def size(self) -> tuple[int, int]:
        """分辨率优先从 PNG 字节流解析，省掉一次设备查询。"""
        if self._size is None:
            self._size = png_size(self._png)
        return self._size

    @property
    def width(self) -> int:
        return self.size[0]

    @property
    def height(self) -> int:
        return self.size[1]

    @property
    def xml_result(self) -> XmlParseResult:
        if self._xml_result is None:
            result = parse_hierarchy(self._xml, width=self.width, height=self.height)
            self.warnings.extend(result.warnings)
            self._xml_result = result
        return self._xml_result

    @property
    def nodes(self) -> list[Element]:
        """UI 树里的全部节点（L1 候选）。"""
        return self.xml_result.nodes

    def visible_nodes(self) -> list[Element]:
        """可见节点，按包围盒面积降序——L1 的默认候选顺序。"""
        nodes = [node for node in self.nodes if node.visible and node.bbox.is_valid()]
        return sorted(nodes, key=lambda node: node.bbox.area, reverse=True)

    @property
    def ocr_lines(self) -> list[OcrLine]:
        if self._ocr_lines is None:
            lines = self._backends.ocr.read(self._png)
            for line in lines:
                if not line.bbox.is_valid():
                    self.warnings.append(f"OCR 行 {line.text!r} 的包围盒非法，已保留但不参与区域过滤")
            self._ocr_lines = sort_reading_order(lines)
        return self._ocr_lines

    @property
    def icons(self) -> list[IconHit]:
        if self._icons is None:
            self._icons = self._backends.icons.detect(self._png)
        return self._icons

    def template_hits(self, name: str, threshold: float = 0.6) -> list[TemplateHit]:
        """在截图里找一张模板图。模板取不到时返回空列表（warning 由后端装配阶段给出）。"""
        key = (name, round(threshold, 4))
        cached = self._templates.get(key)
        if cached is not None:
            return cached
        template = self._backends.load_template(name)
        if template is None:
            self._templates[key] = []
            return []
        hits = self._backends.templates.match(self._png, template, threshold)
        hits = [TemplateHit(name=name, bbox=hit.bbox, score=hit.score) for hit in hits]
        self._templates[key] = hits
        return hits

    # ------------------------------------------------------------------ 指纹

    @property
    def fingerprint(self) -> str:
        if self._fingerprint is None:
            image_hash = hashlib.sha1(self._png).hexdigest()[:16]  # noqa: S324 - 仅用于比对，非安全用途
            if self._xml is not None and self._xml.strip():
                normalized = _INTER_TAG_SPACE.sub("><", self._xml.strip())
                xml_hash = hashlib.sha1(normalized.encode("utf-8")).hexdigest()[:16]  # noqa: S324
                self._fingerprint = f"{image_hash}-{xml_hash}"
                self._fingerprint_kind = "image+xml"
            else:
                self._fingerprint = image_hash
                self._fingerprint_kind = "image"
                self.warnings.append(
                    "本屏指纹仅基于图片：结构变了但图没变的情况检测不出来"
                    "（页面是否变化的断言会因此偏宽松）"
                )
        return self._fingerprint

    @property
    def fingerprint_kind(self) -> str:
        if not self._fingerprint_kind:
            _ = self.fingerprint
        return self._fingerprint_kind

    def is_same_page(self, other: Screen) -> bool:
        return self.fingerprint == other.fingerprint

    # ------------------------------------------------------------------ 报告

    def elements(self) -> Sequence[Element]:
        """供标注与报告使用的候选全集（节点 + OCR 行 + 图标 + 模板命中）。"""
        combined: list[Element] = list(self.nodes)
        combined.extend(
            Element(bbox=line.bbox, text=line.text, source="ocr", level=line.level, score=line.confidence)
            for line in self.ocr_lines
        )
        combined.extend(
            Element(bbox=hit.bbox, text=hit.label, source="icon", level=hit.level, score=hit.score)
            for hit in self.icons
        )
        return combined

    def summary(self) -> dict[str, object]:
        return {
            "label": self.label,
            "size": list(self.size),
            "xml_state": "empty" if not self._xml or not self._xml.strip() else (
                "parsed" if self.xml_result.parsed else "parse_error"
            ),
            "node_count": len(self.nodes),
            "visible_node_count": len(self.visible_nodes()),
            "ocr_line_count": len(self.ocr_lines),
            "icon_count": len(self.icons),
            "fingerprint": self.fingerprint,
            "fingerprint_kind": self.fingerprint_kind,
            "warnings": list(self.warnings),
        }
