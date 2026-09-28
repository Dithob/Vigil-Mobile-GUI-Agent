"""一体化屏幕分析：一次采集，把各后端的结果合并好交给 Agent / 报告。

OCR 与图标检测互不依赖，因此并行跑（两个线程）；合并顺序固定，
所以结果与串行执行完全一致——并行只影响耗时，不影响可复现性。
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from vigil.perception.backends import Backends
from vigil.perception.screen import Screen
from vigil.perception.types import IconHit, OcrLine

__all__ = ["ScreenAnalysis", "analyze"]


@dataclass
class ScreenAnalysis:
    """一屏的分析结果（紧凑视图，适合直接塞进上下文）。"""

    label: str = ""
    size: tuple[int, int] = (0, 0)
    node_count: int = 0
    visible_node_count: int = 0
    ocr_lines: list[OcrLine] = field(default_factory=list)
    icons: list[IconHit] = field(default_factory=list)
    fingerprint: str = ""
    fingerprint_kind: str = ""
    warnings: list[str] = field(default_factory=list)

    def ocr_text(self) -> str:
        """按阅读顺序拼接的全文，便于快速判断页面内容。"""
        return "\n".join(line.text for line in self.ocr_lines)

    def summary(self) -> dict[str, object]:
        return {
            "label": self.label,
            "size": list(self.size),
            "node_count": self.node_count,
            "visible_node_count": self.visible_node_count,
            "ocr_lines": len(self.ocr_lines),
            "icons": len(self.icons),
            "fingerprint_kind": self.fingerprint_kind,
            "warnings": list(self.warnings),
        }


def analyze(
    png: bytes,
    xml: str | None = None,
    *,
    backends: Backends | None = None,
    label: str = "",
    parallel: bool = True,
) -> ScreenAnalysis:
    """对一屏做完整分析。"""
    screen = Screen(png, xml, backends=backends, label=label)

    if parallel:
        with ThreadPoolExecutor(max_workers=2, thread_name_prefix="vigil-perception") as pool:
            ocr_future = pool.submit(lambda: screen.ocr_lines)
            icon_future = pool.submit(lambda: screen.icons)
            ocr_future.result()
            icon_future.result()
    else:  # pragma: no cover - 仅用于对照实验
        _ = screen.ocr_lines
        _ = screen.icons

    return ScreenAnalysis(
        label=screen.label,
        size=screen.size,
        node_count=len(screen.nodes),
        visible_node_count=len(screen.visible_nodes()),
        ocr_lines=list(screen.ocr_lines),
        icons=list(screen.icons),
        fingerprint=screen.fingerprint,
        fingerprint_kind=screen.fingerprint_kind,
        warnings=list(screen.warnings),
    )
