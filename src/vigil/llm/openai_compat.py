"""OpenAI 兼容实现。

只依赖 ``base_url`` + ``model``，因此 DeepSeek / 混元 / 通义 / 本地 vLLM 都能直接接。

``transport`` 可注入：单测里塞一个假 transport 就能完整验证"结构化输出失败→反馈重试"的逻辑，
不需要网络也不需要 API Key。
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Any

from vigil.llm.base import (
    ChatMessage,
    LLMError,
    ModelT,
    SchemaValidationError,
    parse_structured,
    schema_hint,
)

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型标注
    from vigil.config.models import LLMSettings

__all__ = ["OpenAICompatProvider", "Transport"]

# transport(messages, params) -> 文本
Transport = Callable[[list[dict[str, str]], dict[str, Any]], str]


class OpenAICompatProvider:
    """OpenAI 兼容的 LLM 客户端。"""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        temperature: float = 0.2,
        max_tokens: int = 8192,
        timeout: int = 120,
        max_retries: int = 3,
        schema_retry: int = 2,
        transport: Transport | None = None,
    ) -> None:
        self.base_url = base_url
        self.api_key = api_key
        self.model = model
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.timeout = timeout
        self.max_retries = max_retries
        self.schema_retry = schema_retry
        self._transport = transport
        self._client: Any = None

    # ------------------------------------------------------------------ 构造

    @classmethod
    def from_settings(
        cls, settings: LLMSettings, *, transport: Transport | None = None
    ) -> OpenAICompatProvider:
        return cls(
            base_url=settings.base_url,
            api_key=settings.api_key,
            model=settings.model,
            temperature=settings.temperature,
            max_tokens=settings.max_tokens,
            timeout=settings.timeout,
            max_retries=settings.max_retries,
            schema_retry=settings.schema_retry,
            transport=transport,
        )

    def _params(self, **overrides: Any) -> dict[str, Any]:
        params: dict[str, Any] = {
            "model": self.model,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
        }
        params.update({key: value for key, value in overrides.items() if value is not None})
        return params

    def _default_transport(self, messages: list[dict[str, str]], params: dict[str, Any]) -> str:
        if not self.api_key:
            raise LLMError("LLM API Key 为空，无法调用（检查 .env 的 LLM_API_KEY）")
        if self._client is None:
            try:
                from openai import OpenAI  # 延迟导入：不调模型时不加载
            except ImportError as exc:  # pragma: no cover - 依赖缺失
                raise LLMError("未安装 openai 包，无法调用 LLM") from exc
            self._client = OpenAI(
                base_url=self.base_url or None,
                api_key=self.api_key,
                timeout=self.timeout,
                max_retries=self.max_retries,
            )
        response = self._client.chat.completions.create(messages=messages, **params)
        if not response.choices:  # pragma: no cover - 服务端异常
            raise LLMError("LLM 返回了空 choices")
        return response.choices[0].message.content or ""

    # ------------------------------------------------------------------ 能力

    def complete(self, messages: Sequence[ChatMessage], **kwargs: Any) -> str:
        payload = [message.to_dict() for message in messages]
        params = self._params(**kwargs)
        transport = self._transport or self._default_transport
        try:
            return transport(payload, params)
        except LLMError:
            raise
        except Exception as exc:  # noqa: BLE001 - 统一收敛成 LLMError，便于上层处理
            raise LLMError(f"LLM 调用失败：{type(exc).__name__}: {exc}") from exc

    def complete_json(
        self,
        messages: Sequence[ChatMessage],
        schema: type[ModelT],
        **kwargs: Any,
    ) -> ModelT:
        """结构化输出：校验失败时把错误反馈给模型重试，重试次数用尽才抛异常。

        ``retries`` 可覆盖配置里的 ``llm.schema_retry``。
        """
        retries = kwargs.pop("retries", self.schema_retry)
        conversation = list(messages)
        hint = ChatMessage.system(schema_hint(schema))
        # schema 指令放在 system 位（已有 system 时紧随其后），避免部分服务端拒绝非首位的 system
        if conversation and conversation[0].role == "system":
            conversation.insert(1, hint)
        else:
            conversation.insert(0, hint)
        attempts = 0
        last_error = ""
        last_text = ""
        for attempt in range(int(retries) + 1):
            attempts = attempt + 1
            last_text = self.complete(conversation, **kwargs)
            try:
                return parse_structured(last_text, schema)
            except ValueError as exc:
                last_error = str(exc)
                if attempt >= int(retries):
                    break
                conversation.extend(
                    [
                        ChatMessage.assistant(last_text),
                        ChatMessage.user(
                            f"上面的输出未通过校验：{last_error}\n"
                            f"请只重新输出一个合法 JSON 对象，不要解释。"
                        ),
                    ]
                )
        raise SchemaValidationError(attempts, last_error, last_text)
