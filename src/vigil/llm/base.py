"""LLM 抽象层。

铁律：**其它模块一律不许直接 ``import openai``**，必须走本层。
这样换厂商只改 ``base_url`` + ``model``（见 ``configs/llm.providers.yaml``），零代码改动。

本层只提供两种能力：
- ``complete``：纯文本补全；
- ``complete_json``：结构化输出（Pydantic 校验 + 失败反馈重试）。

注意定位：Vigil 双模式主导下，LLM 不再是"三阶段流水线的主力生成器"，
而是 ``LLMDecider``、视觉后端与失败修复共用的能力之一；Agent 主导时模型在 Agent 侧。
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal, Protocol, TypeVar, runtime_checkable

from pydantic import BaseModel, ValidationError

__all__ = [
    "ChatMessage",
    "LLMError",
    "LLMProvider",
    "SchemaValidationError",
    "extract_json",
]

ModelT = TypeVar("ModelT", bound=BaseModel)

Role = Literal["system", "user", "assistant"]


class LLMError(RuntimeError):
    """LLM 调用失败。"""


class SchemaValidationError(LLMError):
    """结构化输出在校验与重试后仍不合法。

    保留 ``attempts`` / ``last_error`` / ``last_text``，便于把原始输出与校验错误
    一起写进执行记录——排查"模型为什么不听话"时这几项是必需的。
    """

    def __init__(self, attempts: int, last_error: str, last_text: str = "") -> None:
        super().__init__(f"结构化输出校验失败（尝试 {attempts} 次）：{last_error}")
        self.attempts = attempts
        self.last_error = last_error
        self.last_text = last_text


@dataclass(frozen=True)
class ChatMessage:
    role: Role
    content: str

    @classmethod
    def system(cls, content: str) -> ChatMessage:
        return cls("system", content)

    @classmethod
    def user(cls, content: str) -> ChatMessage:
        return cls("user", content)

    @classmethod
    def assistant(cls, content: str) -> ChatMessage:
        return cls("assistant", content)

    def to_dict(self) -> dict[str, str]:
        return {"role": self.role, "content": self.content}


@runtime_checkable
class LLMProvider(Protocol):
    """LLM 能力出口。"""

    model: str

    def complete(self, messages: Sequence[ChatMessage], **kwargs: Any) -> str:
        """返回纯文本补全结果。"""
        ...

    def complete_json(
        self,
        messages: Sequence[ChatMessage],
        schema: type[ModelT],
        **kwargs: Any,
    ) -> ModelT:
        """返回通过 ``schema`` 校验的结构化结果。"""
        ...


_FENCE_PATTERN = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)


def extract_json(text: str) -> str:
    """从模型输出里抠出 JSON 文本。

    依次尝试：整体解析 → 去 Markdown 代码围栏 → 取第一个平衡的 ``{...}``。
    找不到时返回原串（交给 ``json.loads`` 报错，错误信息里能看到原文）。
    """
    stripped = text.strip()
    if not stripped:
        return stripped
    fenced = _FENCE_PATTERN.search(stripped)
    if fenced:
        candidate = fenced.group(1).strip()
        if candidate:
            return candidate
    if stripped.startswith("{") or stripped.startswith("["):
        return stripped
    start = stripped.find("{")
    if start == -1:
        return stripped
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(stripped)):
        char = stripped[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return stripped[start : index + 1]
    return stripped[start:]


def parse_structured(text: str, schema: type[ModelT]) -> ModelT:
    """把文本解析成 ``schema``；任何一步失败都抛 ``ValueError``，由调用方决定重试。"""
    payload = extract_json(text)
    try:
        data: Any = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise ValueError(f"输出不是合法 JSON：{exc.msg}（位置 {exc.pos}）") from exc
    try:
        return schema.model_validate(data)
    except ValidationError as exc:
        raise ValueError(f"输出不符合 schema：{exc.errors(include_url=False)}") from exc


def schema_hint(schema: type[BaseModel]) -> str:
    """给模型的 schema 说明：JSON Schema + 强制"只输出 JSON"的指令。"""
    return (
        "只输出一个 JSON 对象，不要输出解释、不要用 Markdown 代码围栏。\n"
        f"必须满足以下 JSON Schema：\n{json.dumps(schema.model_json_schema(), ensure_ascii=False, indent=2)}"
    )
