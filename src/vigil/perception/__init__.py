"""感知层：把驱动给的原始字节变成可查询的屏幕。

- ``types``：几何与识别结果（``BBox`` / ``Element`` / ``OcrLine`` / ``TemplateHit`` / ``IconHit``）
- ``xml``：UI 树解析（容错 + 可解释）
- ``backends``：OCR / 模板匹配 / 图标检测后端协议与空实现
- ``screen``：``Screen``——惰性解析的一次采集结果
- ``analyze``：一体化分析（OCR 与图标并行）
- ``visual``：视觉大模型定位后端（CLI / HTTP，互不自动切换）
- ``annotate``：把候选框画到截图上，作为断言失败的证据

坐标约定：内部像素，对外 0–1000 归一化。
"""

from __future__ import annotations

from vigil.perception.analyze import ScreenAnalysis, analyze
from vigil.perception.annotate import AnnotateResult, annotate, annotate_elements
from vigil.perception.backends import (
    Backends,
    IconDetector,
    NoopIconDetector,
    NoopOcrBackend,
    NoopTemplateMatcher,
    OcrBackend,
    OpenCvTemplateMatcher,
    RapidOcrBackend,
    TemplateMatcher,
    select_backends,
)
from vigil.perception.screen import Screen
from vigil.perception.types import (
    NORMALIZED,
    BBox,
    Element,
    IconHit,
    OcrLine,
    TemplateHit,
    sort_reading_order,
)
from vigil.perception.visual import (
    HttpVisualLocator,
    SubprocessVisualLocator,
    VisualAnswer,
    VisualLocator,
)
from vigil.perception.xml import XmlParseResult, parse_bounds, parse_hierarchy

__all__ = [
    "NORMALIZED",
    "AnnotateResult",
    "Backends",
    "BBox",
    "Element",
    "HttpVisualLocator",
    "IconDetector",
    "IconHit",
    "NoopIconDetector",
    "NoopOcrBackend",
    "NoopTemplateMatcher",
    "OcrBackend",
    "OcrLine",
    "OpenCvTemplateMatcher",
    "RapidOcrBackend",
    "Screen",
    "ScreenAnalysis",
    "SubprocessVisualLocator",
    "TemplateHit",
    "TemplateMatcher",
    "VisualAnswer",
    "VisualLocator",
    "XmlParseResult",
    "analyze",
    "annotate",
    "annotate_elements",
    "parse_bounds",
    "parse_hierarchy",
    "select_backends",
    "sort_reading_order",
]
