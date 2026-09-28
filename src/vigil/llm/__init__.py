"""LLM 层：OpenAI 兼容客户端与统一协议。"""

from __future__ import annotations

from vigil.llm.base import (
    ChatMessage,
    LLMError,
    LLMProvider,
    SchemaValidationError,
    extract_json,
    parse_structured,
)
from vigil.llm.openai_compat import OpenAICompatProvider, Transport

__all__ = [
    "ChatMessage",
    "LLMError",
    "LLMProvider",
    "OpenAICompatProvider",
    "SchemaValidationError",
    "Transport",
    "create_provider",
    "extract_json",
    "parse_structured",
]


def create_provider(settings: object, *, transport: Transport | None = None) -> OpenAICompatProvider:
    """按配置构造 provider。上层只依赖它，不关心厂商。"""
    from vigil.config.models import LLMSettings

    if not isinstance(settings, LLMSettings):
        raise TypeError(f"create_provider 需要 LLMSettings，收到 {type(settings).__name__}")
    return OpenAICompatProvider.from_settings(settings, transport=transport)
