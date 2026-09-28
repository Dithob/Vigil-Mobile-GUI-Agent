"""感知后端协议与默认实现。

设计原则：**后端可缺失，但缺失必须留痕**。
OCR / 模板匹配 / 图标检测 / 视觉定位都需要额外依赖（rapidocr、opencv、模型权重、外部服务），
没装时一律退化为「空结果 + warning」，**不抛异常也不静默**——
"没识别出文字"与"根本没装 OCR"在报告里必须是两件事。
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from vigil.perception.types import (
    BBox,
    IconHit,
    OcrLine,
    TemplateHit,
    sort_reading_order,
)

__all__ = [
    "Backends",
    "IconDetector",
    "NoopIconDetector",
    "NoopOcrBackend",
    "NoopTemplateMatcher",
    "OcrBackend",
    "OpenCvTemplateMatcher",
    "RapidOcrBackend",
    "TemplateMatcher",
    "TemplateStore",
    "select_backends",
]


# ---------------------------------------------------------------------- 协议


@runtime_checkable
class OcrBackend(Protocol):
    """OCR：把截图变成按阅读顺序排列的文字行。"""

    name: str

    def read(self, png: bytes) -> list[OcrLine]: ...


@runtime_checkable
class TemplateMatcher(Protocol):
    """模板匹配：在截图里找一张已知小图。"""

    name: str

    def match(self, png: bytes, template: bytes, threshold: float) -> list[TemplateHit]: ...


@runtime_checkable
class IconDetector(Protocol):
    """图标检测：找出界面上的图标及其类别。"""

    name: str

    def detect(self, png: bytes) -> list[IconHit]: ...


TemplateStore = Callable[[str], bytes | None]
"""按名字取模板图字节；找不到返回 ``None``。"""


# ---------------------------------------------------------------------- 空实现


class NoopOcrBackend:
    """未安装 OCR 时的兜底：永远返回空列表。"""

    name = "noop-ocr"

    def read(self, png: bytes) -> list[OcrLine]:
        return []


class NoopTemplateMatcher:
    """未安装 OpenCV 时的兜底：永不命中。

    注意这是**显式选择**而非静默失败：``select_backends`` 会同时返回一条 warning。
    """

    name = "noop-template"

    def match(self, png: bytes, template: bytes, threshold: float) -> list[TemplateHit]:
        return []


class NoopIconDetector:
    name = "noop-icons"

    def detect(self, png: bytes) -> list[IconHit]:
        return []


# ---------------------------------------------------------------------- 真实实现（依赖缺失时不可用）


class RapidOcrBackend:
    """基于 rapidocr_onnxruntime 的本地 OCR。首次调用时才加载引擎与模型。"""

    name = "rapidocr"

    def __init__(self) -> None:
        self._engine: Callable[[Any], Any] | None = None

    @staticmethod
    def available() -> bool:
        try:
            import rapidocr_onnxruntime  # noqa: F401
        except ImportError:
            return False
        return True

    def _load(self) -> Callable[[Any], Any]:
        if self._engine is None:
            from rapidocr_onnxruntime import RapidOCR

            self._engine = RapidOCR()
        return self._engine

    def read(self, png: bytes) -> list[OcrLine]:
        import io

        import numpy as np
        from PIL import Image

        image = np.asarray(Image.open(io.BytesIO(png)).convert("RGB"))
        raw = self._load()(image)
        lines: list[OcrLine] = []
        for item in (raw[0] if isinstance(raw, tuple) else raw) or []:
            points, text, score = item[0], item[1], item[2]
            xs = [int(point[0]) for point in points]
            ys = [int(point[1]) for point in points]
            lines.append(
                OcrLine(
                    text=str(text),
                    bbox=BBox(min(xs), min(ys), max(xs), max(ys)),
                    confidence=float(score),
                )
            )
        return lines


class OpenCvTemplateMatcher:
    """基于 OpenCV 的多尺度模板匹配。"""

    name = "opencv-template"

    @staticmethod
    def available() -> bool:
        try:
            import cv2  # noqa: F401
        except ImportError:
            return False
        return True

    def match(self, png: bytes, template: bytes, threshold: float) -> list[TemplateHit]:
        import cv2
        import numpy as np

        screen = cv2.imdecode(np.frombuffer(png, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        tpl = cv2.imdecode(np.frombuffer(template, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        if screen is None or tpl is None or tpl.size == 0 or tpl.shape[0] > screen.shape[0]:
            return []
        response = cv2.matchTemplate(screen, tpl, cv2.TM_CCOEFF_NORMED)
        _, max_score, _, max_loc = cv2.minMaxLoc(response)
        if float(max_score) < threshold:
            return []
        height, width = tpl.shape[:2]
        x, y = int(max_loc[0]), int(max_loc[1])
        return [
            TemplateHit(
                name="",
                bbox=BBox(x, y, x + width, y + height),
                score=float(max_score),
            )
        ]


# ---------------------------------------------------------------------- 装配


@dataclass
class Backends:
    """一屏所需的全套感知后端，以及装配过程中的告警。"""

    ocr: OcrBackend = field(default_factory=NoopOcrBackend)
    templates: TemplateMatcher = field(default_factory=NoopTemplateMatcher)
    icons: IconDetector = field(default_factory=NoopIconDetector)
    template_store: TemplateStore | None = None
    visual: object | None = None  # vigil.perception.visual.VisualLocator
    warnings: list[str] = field(default_factory=list)

    def load_template(self, name: str) -> bytes | None:
        if self.template_store is None:
            return None
        return self.template_store(name)


def select_backends(
    *,
    ocr: OcrBackend | None = None,
    templates: TemplateMatcher | None = None,
    icons: IconDetector | None = None,
    template_store: TemplateStore | None = None,
    visual: object | None = None,
    prefer_real: bool = True,
) -> Backends:
    """选定后端。显式传入的优先；否则在 ``prefer_real`` 下尝试真实实现并记录降级原因。"""
    warnings: list[str] = []

    if ocr is not None:
        chosen_ocr: OcrBackend = ocr
    elif prefer_real and RapidOcrBackend.available():
        chosen_ocr = RapidOcrBackend()
    else:
        chosen_ocr = NoopOcrBackend()
        warnings.append(
            "未启用 OCR 后端（未装 rapidocr_onnxruntime 或 prefer_real=False）："
            "L2 文本证据源将始终落空"
        )

    if templates is not None:
        chosen_templates: TemplateMatcher = templates
    elif prefer_real and OpenCvTemplateMatcher.available():
        chosen_templates = OpenCvTemplateMatcher()
    else:
        chosen_templates = NoopTemplateMatcher()
        warnings.append(
            "未启用模板匹配（未装 opencv-python 或 prefer_real=False）：L3 模板证据源永不命中"
        )

    chosen_icons: IconDetector = icons if icons is not None else NoopIconDetector()
    if icons is None:
        warnings.append("未启用图标检测：图标不会进入候选（后续可接 OmniParser 等后端）")
    if template_store is None:
        warnings.append("未配置模板库：or_template 会因取不到模板图而落空")

    return Backends(
        ocr=chosen_ocr,
        templates=chosen_templates,
        icons=chosen_icons,
        template_store=template_store,
        visual=visual,
        warnings=warnings,
    )


def reading_order(items: Sequence[OcrLine]) -> list[OcrLine]:
    """OCR 结果按阅读顺序排列（左→右、上→下）。"""
    return sort_reading_order(items)
