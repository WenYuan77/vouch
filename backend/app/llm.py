"""A thin model-client seam.

The graph and the checker talk to ``LLMClient``; they never import an SDK. Two
implementations sit behind it:

* ``AnthropicLLM`` - Claude, through the Messages API.
* ``OpenAILLM``    - OpenAI models, through the Responses API.

``RoutedLLM`` picks between them per call, from the model name, so the agent
and the checker can come from different vendors. The test suite plugs in a
scripted stand-in that implements the same two methods.

Conversation history has one canonical shape, the one the graph stores:
``{"role", "content"}`` messages whose assistant content is a list of ``text``
and ``tool_use`` blocks. Each adapter translates at its own edge. A provider
may also tuck its native output into an extra ``provider_items`` block so it
can replay its own turns exactly; other providers ignore that block.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, ClassVar, Protocol, TypeVar

import anthropic
import openai
from pydantic import BaseModel, ValidationError

from .config import Settings, cost_usd, split_model

T = TypeVar("T", bound=BaseModel)

PROVIDER_ITEMS = "provider_items"


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read: int = 0
    cache_write: int = 0

    def cost(self, model: str) -> float:
        return cost_usd(
            model, self.input_tokens, self.output_tokens, self.cache_read, self.cache_write
        )

    @property
    def total_input(self) -> int:
        return self.input_tokens + self.cache_read + self.cache_write


@dataclass
class ToolCall:
    id: str
    name: str
    input: dict[str, Any]


@dataclass
class LLMResponse:
    content: list[dict[str, Any]]  # assistant content blocks, JSON-safe, stored as history
    text: str
    tool_calls: list[ToolCall]
    stop_reason: str  # "end_turn" | "tool_use" | "max_tokens" | "refusal"
    usage: Usage = field(default_factory=Usage)


@dataclass
class ParsedResponse[T]:
    parsed: T | None
    stop_reason: str
    usage: Usage = field(default_factory=Usage)


class LLMError(Exception):
    """A model call failed in a way the caller should surface, not retry."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class LLMClient(Protocol):
    simulated: bool

    async def complete(
        self,
        *,
        model: str,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        max_tokens: int,
        effort: str,
    ) -> LLMResponse: ...

    async def parse(
        self,
        *,
        model: str,
        system: str,
        messages: list[dict[str, Any]],
        schema: type[T],
        max_tokens: int,
        effort: str,
    ) -> ParsedResponse[T]: ...


def _translate(exc: Exception, sdk: Any) -> LLMError:
    """Map an SDK exception to an error the UI can show. Both SDKs share these class names."""
    if isinstance(exc, sdk.RateLimitError):
        return LLMError("rate_limited", "The model is rate limited right now. Try again shortly.")
    if isinstance(exc, sdk.AuthenticationError | sdk.PermissionDeniedError):
        return LLMError("auth", "The server's model credentials are not valid.")
    if isinstance(exc, sdk.NotFoundError):
        return LLMError("bad_request", "The configured model was not found for these credentials.")
    if isinstance(exc, sdk.BadRequestError):
        return LLMError("bad_request", f"The model rejected the request: {exc.message}")
    if isinstance(exc, sdk.APIStatusError):
        return LLMError("unavailable", f"The model service returned {exc.status_code}.")
    if isinstance(exc, sdk.APIConnectionError):
        return LLMError("unavailable", "Could not reach the model service.")
    return LLMError("unavailable", "The model call failed.")


# ------------------------------------------------------------------ Anthropic


def _without_foreign_blocks(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop other providers' native payloads. Messages without one pass through untouched,
    so Claude's own turns (thinking blocks included) reach the API exactly as they arrived."""
    cleaned = []
    for message in messages:
        content = message["content"]
        if isinstance(content, list) and any(b.get("type") == PROVIDER_ITEMS for b in content):
            message = {
                **message,
                "content": [b for b in content if b.get("type") != PROVIDER_ITEMS],
            }
        cleaned.append(message)
    return cleaned


class AnthropicLLM:
    simulated = False

    def __init__(self, client: anthropic.AsyncAnthropic | None = None) -> None:
        # Credentials resolve from the environment. The SDK already retries
        # rate limits and transient 5xx responses with backoff.
        self.client = client or anthropic.AsyncAnthropic(max_retries=2, timeout=60.0)

    async def complete(
        self,
        *,
        model: str,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        max_tokens: int,
        effort: str,
    ) -> LLMResponse:
        kwargs: dict[str, Any] = {
            "model": model,
            "max_tokens": max_tokens,
            "system": system,
            "messages": _without_foreign_blocks(messages),
            # The system prompt, tool list and earlier turns are a stable prefix.
            "cache_control": {"type": "ephemeral"},
        }
        if effort:
            kwargs["output_config"] = {"effort": effort}
        if tools:
            kwargs["tools"] = tools
        try:
            response = await self.client.messages.create(**kwargs)
        except anthropic.APIError as exc:
            raise _translate(exc, anthropic) from exc

        # Content blocks (thinking blocks included) go back to the API exactly as
        # they arrived, so serialise them the same way the SDK itself would.
        content = [b.model_dump(mode="json", exclude_unset=True) for b in response.content]
        return LLMResponse(
            content=content,
            text="".join(b.text for b in response.content if b.type == "text").strip(),
            tool_calls=[
                ToolCall(id=b.id, name=b.name, input=b.input if isinstance(b.input, dict) else {})
                for b in response.content
                if b.type == "tool_use"
            ],
            stop_reason=response.stop_reason or "end_turn",
            usage=self._usage(response.usage),
        )

    async def parse(
        self,
        *,
        model: str,
        system: str,
        messages: list[dict[str, Any]],
        schema: type[T],
        max_tokens: int,
        effort: str,
    ) -> ParsedResponse[T]:
        kwargs: dict[str, Any] = {"output_config": {"effort": effort}} if effort else {}
        try:
            response = await self.client.messages.parse(
                model=model,
                max_tokens=max_tokens,
                system=system,
                messages=messages,
                output_format=schema,
                **kwargs,
            )
        except anthropic.APIError as exc:
            raise _translate(exc, anthropic) from exc
        stop_reason = response.stop_reason or "end_turn"
        # A refusal or a truncated response carries no valid object.
        parsed = response.parsed_output if stop_reason == "end_turn" else None
        return ParsedResponse(
            parsed=parsed, stop_reason=stop_reason, usage=self._usage(response.usage)
        )

    @staticmethod
    def _usage(raw: Any) -> Usage:
        return Usage(
            input_tokens=getattr(raw, "input_tokens", 0) or 0,
            output_tokens=getattr(raw, "output_tokens", 0) or 0,
            cache_read=getattr(raw, "cache_read_input_tokens", 0) or 0,
            cache_write=getattr(raw, "cache_creation_input_tokens", 0) or 0,
        )


# --------------------------------------------------------------------- OpenAI


def _text_of(content: Any) -> str:
    if isinstance(content, str):
        return content
    return "".join(b.get("text", "") for b in content if b.get("type") == "text")


def to_openai_input(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Canonical history -> Responses API input items."""
    items: list[dict[str, Any]] = []
    for message in messages:
        role, content = message["role"], message["content"]
        if role == "system":
            # Operator notes. The system prompt itself travels as `instructions`.
            items.append({"role": "developer", "content": _text_of(content)})
        elif role == "user":
            results = (
                [b for b in content if b.get("type") == "tool_result"]
                if isinstance(content, list)
                else []
            )
            for block in results:
                items.append(
                    {
                        "type": "function_call_output",
                        "call_id": block["tool_use_id"],
                        "output": block["content"],
                    }
                )
            if not results:
                items.append({"role": "user", "content": _text_of(content)})
        else:
            native = next(
                (
                    b
                    for b in content
                    if b.get("type") == PROVIDER_ITEMS and b.get("provider") == "openai"
                ),
                None,
            )
            if native:
                # This model's own turn: replay every output item, reasoning included,
                # in its original order.
                items.extend(native["items"])
                continue
            # A turn written by the app or by another provider: rebuild it.
            if text := _text_of(content):
                items.append({"role": "assistant", "content": text})
            for block in content:
                if block.get("type") == "tool_use":
                    items.append(
                        {
                            "type": "function_call",
                            "call_id": block["id"],
                            "name": block["name"],
                            "arguments": json.dumps(block["input"]),
                        }
                    )
    return items


def to_openai_tools(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "name": tool["name"],
            "description": tool["description"],
            "parameters": tool["input_schema"],
            # Arguments are validated server-side with Pydantic, which gives the
            # model a readable error to recover from; optional fields stay optional.
            "strict": False,
        }
        for tool in tools
    ]


class OpenAILLM:
    simulated = False

    def __init__(self, client: openai.AsyncOpenAI | None = None) -> None:
        self.client = client or openai.AsyncOpenAI(max_retries=2, timeout=60.0)

    @staticmethod
    def _common(model: str, system: str, max_tokens: int, effort: str) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "model": model,
            "instructions": system,
            "max_output_tokens": max_tokens,
            # Stateless: the app owns conversation history, nothing is kept server-side.
            "store": False,
        }
        if effort:
            kwargs["reasoning"] = {"effort": effort}
        return kwargs

    @staticmethod
    def _usage(raw: Any) -> Usage:
        if raw is None:
            return Usage()
        cached = getattr(raw.input_tokens_details, "cached_tokens", 0) or 0
        return Usage(
            input_tokens=max(0, (raw.input_tokens or 0) - cached),
            output_tokens=raw.output_tokens or 0,
            cache_read=cached,
        )

    @staticmethod
    def _stop_reason(response: Any, *, refused: bool, tool_calls: bool) -> str:
        if response.status == "incomplete":
            reason = getattr(response.incomplete_details, "reason", None)
            return "refusal" if reason == "content_filter" else "max_tokens"
        if refused:
            return "refusal"
        return "tool_use" if tool_calls else "end_turn"

    async def complete(
        self,
        *,
        model: str,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        max_tokens: int,
        effort: str,
    ) -> LLMResponse:
        kwargs = self._common(model, system, max_tokens, effort)
        if tools:
            kwargs["tools"] = to_openai_tools(tools)
        try:
            response = await self.client.responses.create(input=to_openai_input(messages), **kwargs)
        except openai.APIError as exc:
            raise _translate(exc, openai) from exc

        texts: list[str] = []
        tool_calls: list[ToolCall] = []
        refused = False
        for item in response.output:
            if item.type == "function_call":
                try:
                    arguments = json.loads(item.arguments or "{}")
                except json.JSONDecodeError:
                    arguments = {}  # the tool's own validation reports what is missing
                tool_calls.append(
                    ToolCall(
                        id=item.call_id,
                        name=item.name,
                        input=arguments if isinstance(arguments, dict) else {},
                    )
                )
            elif item.type == "message" and getattr(item, "phase", None) != "commentary":
                for part in item.content:
                    if part.type == "output_text":
                        texts.append(part.text)
                    elif part.type == "refusal":
                        refused = True

        text = "".join(texts).strip()
        content: list[dict[str, Any]] = [{"type": "text", "text": text}] if text else []
        content += [
            {"type": "tool_use", "id": c.id, "name": c.name, "input": c.input} for c in tool_calls
        ]
        content.append(
            {
                "type": PROVIDER_ITEMS,
                "provider": "openai",
                "items": [item.to_dict(mode="json") for item in response.output],
            }
        )
        return LLMResponse(
            content=content,
            text=text,
            tool_calls=tool_calls,
            stop_reason=self._stop_reason(response, refused=refused, tool_calls=bool(tool_calls)),
            usage=self._usage(response.usage),
        )

    async def parse(
        self,
        *,
        model: str,
        system: str,
        messages: list[dict[str, Any]],
        schema: type[T],
        max_tokens: int,
        effort: str,
    ) -> ParsedResponse[T]:
        try:
            response = await self.client.responses.parse(
                input=to_openai_input(messages),
                text_format=schema,
                **self._common(model, system, max_tokens, effort),
            )
        except openai.APIError as exc:
            raise _translate(exc, openai) from exc
        except (ValidationError, json.JSONDecodeError):
            # The model's JSON was cut off or did not fit the schema.
            return ParsedResponse(parsed=None, stop_reason="max_tokens")

        refused = any(
            part.type == "refusal"
            for item in response.output
            if item.type == "message"
            for part in item.content
        )
        stop_reason = self._stop_reason(response, refused=refused, tool_calls=False)
        parsed = response.output_parsed if stop_reason == "end_turn" else None
        return ParsedResponse(
            parsed=parsed, stop_reason=stop_reason, usage=self._usage(response.usage)
        )


# -------------------------------------------------------------------- routing


class RoutedLLM:
    """Sends each call to the provider its model belongs to.

    Clients are created on first use, so a deployment that only uses one
    provider never needs the other's credentials.
    """

    simulated = False
    _factories: ClassVar[dict[str, type]] = {"anthropic": AnthropicLLM, "openai": OpenAILLM}

    def __init__(self, clients: dict[str, LLMClient] | None = None) -> None:
        self._clients: dict[str, LLMClient] = dict(clients or {})

    def _route(self, spec: str) -> tuple[LLMClient, str]:
        provider, model = split_model(spec)
        if provider not in self._clients:
            try:
                self._clients[provider] = self._factories[provider]()
            except (anthropic.AnthropicError, openai.OpenAIError) as exc:
                raise LLMError("auth", f"No usable {provider} credentials: {exc}") from exc
        return self._clients[provider], model

    async def complete(self, *, model: str, **kwargs: Any) -> LLMResponse:
        client, name = self._route(model)
        return await client.complete(model=name, **kwargs)

    async def parse(self, *, model: str, **kwargs: Any) -> ParsedResponse[Any]:
        client, name = self._route(model)
        return await client.parse(model=name, **kwargs)


def make_llm(settings: Settings) -> LLMClient:
    """The live client for these settings. Fails early if a needed key is missing."""
    router = RoutedLLM()
    for spec in (settings.agent_model, settings.checker_model):
        router._route(spec)
    return router
