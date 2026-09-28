"""LLM 层单测：结构化输出的解析、失败反馈重试与错误语义（全部离线）。

用注入的 ``transport`` 假实现替代真实网络调用——这样"模型输出不合法 JSON 时会不会重试、
重试时说没说清错在哪、重试用尽后抛什么"这几件事都能被确定性验证。
"""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import BaseModel

from vigil.llm import (
    ChatMessage,
    LLMError,
    OpenAICompatProvider,
    SchemaValidationError,
    extract_json,
    parse_structured,
)


class StepPlan(BaseModel):
    step: str
    count: int


def make_provider(responses: list[str], **kwargs: Any) -> tuple[OpenAICompatProvider, list[list[Any]]]:
    calls: list[list[Any]] = []

    def transport(messages: list[dict[str, str]], params: dict[str, Any]) -> str:
        calls.append(list(messages))
        return responses[min(len(calls) - 1, len(responses) - 1)]

    provider = OpenAICompatProvider(
        base_url="http://127.0.0.1:8000/v1",
        api_key="sk-test",
        model="test-model",
        transport=transport,
        **kwargs,
    )
    return provider, calls


# ---------------------------------------------------------------------- 文本解析


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ('{"a": 1}', '{"a": 1}'),
        ("```json\n{\"a\": 1}\n```", '{"a": 1}'),
        ("```\n{\"a\": 1}\n```", '{"a": 1}'),
        ('好的，结果是：{"a": 1} 完毕', '{"a": 1}'),
        ('{"a": {"b": 2}, "c": "}"}', '{"a": {"b": 2}, "c": "}"}'),
        ("没有任何 JSON", "没有任何 JSON"),
    ],
)
def test_extract_json_variants(raw: str, expected: str) -> None:
    assert extract_json(raw) == expected


def test_parse_structured_reports_schema_mismatch() -> None:
    with pytest.raises(ValueError, match="不符合 schema"):
        parse_structured('{"step": "a"}', StepPlan)


# ---------------------------------------------------------------------- 结构化输出


def test_complete_json_accepts_fenced_output() -> None:
    provider, calls = make_provider(['```json\n{"step": "打开首页", "count": 2}\n```'])

    plan = provider.complete_json([ChatMessage.user("规划两步")], StepPlan)

    assert plan.step == "打开首页" and plan.count == 2
    assert len(calls) == 1


def test_complete_json_retries_with_error_feedback() -> None:
    provider, calls = make_provider(
        ["这不是 JSON", '{"step": "重试成功", "count": 1}'], schema_retry=2
    )

    plan = provider.complete_json([ChatMessage.system("你是测试助手"), ChatMessage.user("做点事")], StepPlan)

    assert plan.step == "重试成功"
    assert len(calls) == 2
    feedback = calls[1][-1]["content"]
    assert "未通过校验" in feedback and "合法 JSON" in feedback
    # schema 指令插在 system 位（已有 system 时紧随其后）
    assert calls[0][0]["role"] == "system" and calls[0][1]["role"] == "system"
    assert "JSON Schema" in calls[0][1]["content"]


def test_complete_json_exhausts_retries() -> None:
    provider, calls = make_provider(["还是不合法"], schema_retry=1)

    with pytest.raises(SchemaValidationError) as excinfo:
        provider.complete_json([ChatMessage.user("做点事")], StepPlan)

    assert excinfo.value.attempts == 2
    assert excinfo.value.last_text == "还是不合法"
    assert len(calls) == 2


def test_complete_json_respects_per_call_retry_override() -> None:
    provider, calls = make_provider(["坏输出"])

    with pytest.raises(SchemaValidationError) as excinfo:
        provider.complete_json([ChatMessage.user("做点事")], StepPlan, retries=0)

    assert excinfo.value.attempts == 1
    assert len(calls) == 1


# ---------------------------------------------------------------------- 错误语义


def test_missing_api_key_raises_llm_error() -> None:
    provider = OpenAICompatProvider(base_url="http://x/v1", api_key="", model="m")

    with pytest.raises(LLMError, match="API Key 为空"):
        provider.complete([ChatMessage.user("hi")])


def test_transport_exception_becomes_llm_error() -> None:
    def broken_transport(messages: list[dict[str, str]], params: dict[str, Any]) -> str:
        raise OSError("连接被拒绝")

    provider = OpenAICompatProvider(
        base_url="http://x/v1", api_key="sk-test", model="m", transport=broken_transport
    )

    with pytest.raises(LLMError, match="连接被拒绝"):
        provider.complete([ChatMessage.user("hi")])


def test_chat_message_helpers() -> None:
    assert ChatMessage.system("s").to_dict() == {"role": "system", "content": "s"}
    assert ChatMessage.user("u").role == "user"
    assert ChatMessage.assistant("a").role == "assistant"
