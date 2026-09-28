"""视觉大模型定位后端（L3 的语义分支）。

两个实现**互不自动切换**（与参考原型一致）：CLI 版与 HTTP 版的时延、配额、部署形态
差别很大，静默兜底会让"为什么这次慢了 20 倍"变得无从解释。选哪个由调用方显式决定。

两者都只做一件事：给图 + 提示词，返回一个归一化包围盒。
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

from pydantic import BaseModel, ValidationError

from vigil.device.png import png_size
from vigil.perception.types import BBox, Element

__all__ = [
    "HttpVisualLocator",
    "SubprocessVisualLocator",
    "VisualAnswer",
    "VisualLocator",
]


class VisualAnswer(BaseModel):
    """视觉模型的约定返回：找到了给 ``bbox_1000``，没找到就 ``found=False``。"""

    found: bool = False
    bbox_1000: tuple[int, int, int, int] | None = None
    label: str = ""
    confidence: float = 1.0


@dataclass
class _Warnable:
    warnings: list[str] = field(default_factory=list)


@runtime_checkable
class VisualLocator(Protocol):
    name: str

    def locate(self, png: bytes, prompt: str, *, region: BBox | None = None) -> Element | None: ...


def _prompt_with_region(prompt: str, region: BBox, png: bytes) -> str:
    """把区域以 0–1000 归一化坐标写进提示词。"""
    width, height = png_size(png)
    box_1000 = region.to_1000(width, height)
    return f"{prompt}（只看这块区域：{box_1000}，坐标为 0-1000 归一化）"


def _answer_to_element(answer: VisualAnswer, png: bytes, name: str) -> Element | None:
    if not answer.found or answer.bbox_1000 is None:
        return None
    width, height = png_size(png)
    bbox = BBox.from_1000(*answer.bbox_1000, width, height)
    if not bbox.is_valid():
        return None
    return Element(
        bbox=bbox,
        text=answer.label,
        source=name,
        level="L3",
        score=answer.confidence,
    )


class SubprocessVisualLocator(_Warnable):
    """CLI 后端：``command + [prompt]``，截图走 stdin，stdout 需返回 ``VisualAnswer`` JSON。

    典型用法是把本机的一个 VLM 命令行工具包起来。启动成本高但数据不出域。
    """

    name = "subprocess-vlm"

    def __init__(
        self,
        command: Sequence[str],
        *,
        timeout: int = 60,
        extra_args: Sequence[str] = (),
    ) -> None:
        self.command = list(command)
        self.timeout = timeout
        self.extra_args = list(extra_args)
        self.warnings = []

    def available(self) -> bool:
        return bool(self.command)

    def locate(self, png: bytes, prompt: str, *, region: BBox | None = None) -> Element | None:
        if region is not None:
            prompt = _prompt_with_region(prompt, region, png)
        argv = [*self.command, *self.extra_args, prompt]
        try:
            completed = subprocess.run(  # noqa: S603 - 命令由调用方显式提供
                argv,
                input=png,
                capture_output=True,
                timeout=self.timeout,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            self.warnings.append(f"视觉 CLI 调用失败：{type(exc).__name__}: {exc}")
            return None
        if completed.returncode != 0:
            stderr = completed.stderr.decode("utf-8", errors="replace")[:200]
            self.warnings.append(f"视觉 CLI 退出码 {completed.returncode}：{stderr}")
            return None
        try:
            answer = VisualAnswer.model_validate(
                json.loads(completed.stdout.decode("utf-8", errors="replace"))
            )
        except (json.JSONDecodeError, ValidationError) as exc:
            self.warnings.append(f"视觉 CLI 输出不是合法 VisualAnswer JSON：{exc}")
            return None
        return _answer_to_element(answer, png, self.name)


class HttpVisualLocator(_Warnable):
    """HTTP 后端：需要调用方提供 ``complete_vision``（多模态补全）。

    边界说明：多模态请求必须走 ``vigil.llm``（其它模块不许直接 import openai），
    而 ``llm.complete_vision`` 属于 Phase 4 的内容；在此之前本后端显式不可用，
    **不假装能调**——传入 ``complete_vision`` 即可立即启用。
    """

    name = "http-vlm"

    def __init__(
        self,
        complete_vision: Callable[[bytes, str], str] | None = None,
        *,
        model: str = "",
    ) -> None:
        self._complete_vision = complete_vision
        self.model = model
        self.warnings = []

    def available(self) -> bool:
        return self._complete_vision is not None

    def locate(self, png: bytes, prompt: str, *, region: BBox | None = None) -> Element | None:
        if self._complete_vision is None:
            self.warnings.append(
                "视觉 HTTP 后端未启用：需要注入 complete_vision（llm.complete_vision 在 Phase 4 提供）"
            )
            return None
        if region is not None:
            prompt = _prompt_with_region(prompt, region, png)
        raw = self._complete_vision(png, prompt)
        try:
            answer = VisualAnswer.model_validate(json.loads(raw))
        except (json.JSONDecodeError, ValidationError) as exc:
            self.warnings.append(f"视觉 HTTP 后端输出不是合法 VisualAnswer JSON：{exc}")
            return None
        return _answer_to_element(answer, png, self.name)
