"""Shared fixtures. The suite never touches the network or a real model:
stores are served by an in-process transport and the model is a scripted fake."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
import pytest
from httpx import ASGITransport, AsyncClient

from app.builder import Starters, load_demo_store
from app.catalog import StoreIndex
from app.config import Settings
from app.fetch import Fetcher, FetchError
from app.llm import LLMResponse, ParsedResponse, ToolCall, Usage
from app.main import create_app
from app.report import Grade
from app.schemas import CheckResult, Claim

PUBLIC_IP = "93.184.216.34"


@pytest.fixture(scope="session")
def demo_index() -> StoreIndex:
    return StoreIndex(load_demo_store())


def make_settings(tmp_path: Path, **overrides: Any) -> Settings:
    defaults: dict[str, Any] = {
        "agent_model": "claude-haiku-5-5",
        "checker_model": "claude-haiku-5-5",
        "db_path": tmp_path / "test.db",
        "frontend_dist": tmp_path / "no-frontend",
        "embeddings": "off",
        "fetch_pause_s": 0,
        "rate_limit_per_minute": 1000,
        "rate_limit_per_day": 10000,
    }
    # _env_file=None: a developer's own backend/.env must not change test behaviour.
    return Settings(_env_file=None, **{**defaults, **overrides})


# ------------------------------------------------------------ fake models


def text_response(text: str, stop_reason: str = "end_turn") -> LLMResponse:
    return LLMResponse(
        content=[{"type": "text", "text": text}] if text else [],
        text=text,
        tool_calls=[],
        stop_reason=stop_reason,
        usage=Usage(input_tokens=100, output_tokens=20),
    )


def tool_response(name: str, tool_input: dict[str, Any], call_id: str = "call_1") -> LLMResponse:
    return LLMResponse(
        content=[{"type": "tool_use", "id": call_id, "name": name, "input": tool_input}],
        text="",
        tool_calls=[ToolCall(id=call_id, name=name, input=tool_input)],
        stop_reason="tool_use",
        usage=Usage(input_tokens=100, output_tokens=20),
    )


def claim(
    statement: str, *, supported: bool = True, source: str = "", kind: str = "detail"
) -> Claim:
    return Claim(
        statement=statement,
        kind=kind,
        supported=supported,
        source=source if supported else "",
        problem="" if supported else "The evidence says nothing about this.",
    )


class ScriptedLLM:
    """Plays back a fixed list of assistant responses and checker results.

    ``replies`` are returned by ``complete`` in order (the last one repeats).
    ``checks`` are the checker's claim lists, in order; once they run out the
    checker finds no claims. The report grader always answers ``grade``.
    """

    def __init__(
        self,
        replies: list[LLMResponse],
        checks: list[list[Claim]] | None = None,
        grade: bool = True,
        starters: Starters | None = None,
    ) -> None:
        self.replies = list(replies)
        self.checks = list(checks or [])
        self.grade = grade
        self.starters = starters
        self.requests: list[dict[str, Any]] = []
        self.check_requests: list[dict[str, Any]] = []

    async def complete(self, **kwargs: Any) -> LLMResponse:
        # Snapshot the history: the graph keeps appending to the same list.
        self.requests.append({**kwargs, "messages": json.loads(json.dumps(kwargs["messages"]))})
        return self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]

    async def parse(self, *, schema: type, **kwargs: Any) -> ParsedResponse:
        usage = Usage(input_tokens=200, output_tokens=40)
        if schema is CheckResult:
            self.check_requests.append(kwargs)
            claims = self.checks.pop(0) if self.checks else []
            parsed: Any = CheckResult(claims=claims)
        elif schema is Starters:
            parsed = self.starters
        elif schema is Grade:
            parsed = Grade(passed=self.grade, reason="Scripted grade.")
        else:  # pragma: no cover - a new schema needs a branch here
            raise AssertionError(f"unexpected schema {schema}")
        return ParsedResponse(parsed=parsed, stop_reason="end_turn", usage=usage)


# ------------------------------------------------------------ a fake store


def product(handle: str, title: str, price: str, **extra: Any) -> dict[str, Any]:
    """A product as Shopify's /products.json gives it."""
    return {
        "id": abs(hash(handle)) % 10_000_000,
        "handle": handle,
        "title": title,
        "vendor": "Tidewater",
        "product_type": extra.get("product_type", "Mugs"),
        "tags": extra.get("tags", ["ceramic", "handmade"]),
        "body_html": extra.get("body_html", f"<p>{title}, made by hand.</p>"),
        "options": [{"name": "Colour", "values": ["Blue", "White"]}],
        "variants": extra.get(
            "variants",
            [
                {
                    "id": 9000 + i,
                    "title": colour,
                    "price": price,
                    "compare_at_price": extra.get("compare_at"),
                    "available": i == 0,
                    "sku": f"{handle}-{colour}".upper(),
                }
                for i, colour in enumerate(["Blue", "White"])
            ],
        ),
        "images": [{"src": f"https://cdn.shopify.com/s/files/{handle}.jpg"}],
    }


POLICY_HTML = (
    "<html><body><nav>Menu</nav><div class='shopify-policy__body'><div class='rte'>"
    "<h1>Refund policy</h1><p>You can return unused mugs within 14 days of delivery for a "
    "full refund. Return shipping is paid by the customer.</p></div></div></body></html>"
)


def store_pages(**overrides: Any) -> dict[str, tuple[int, str, str]]:
    """Path -> (status, content type, body) for a small, well-behaved Shopify store."""
    products = [
        product("harbour-mug", "Harbour Mug", "24.00"),
        product("lighthouse-teapot", "Lighthouse Teapot", "58.00", compare_at="72.00"),
        product("gift-card", "Gift Card", "0.00"),  # a zero-price placeholder: dropped
    ]
    pages = {
        "/robots.txt": (200, "text/plain", "User-agent: *\nDisallow: /checkout\n"),
        "/products.json": (200, "application/json", json.dumps({"products": products})),
        "/meta.json": (
            200,
            "application/json",
            json.dumps({"name": "Tidewater Ceramics", "currency": "GBP", "country": "GB"}),
        ),
        "/policies/refund-policy": (200, "text/html", POLICY_HTML),
        "/policies/shipping-policy": (404, "text/html", "Not found"),
    }
    pages.update(overrides)
    return pages


def store_transport(
    pages: dict[str, tuple[int, str, str]], seen: list[httpx.Request] | None = None
) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        status, content_type, body = pages.get(request.url.path, (404, "text/plain", "nope"))
        if status in (301, 302, 307, 308):
            return httpx.Response(status, headers={"location": body})
        return httpx.Response(status, headers={"content-type": content_type}, content=body)

    return httpx.MockTransport(handler)


async def public_resolver(host: str) -> str:
    """Stands in for DNS: every name is public except the ones a test marks private."""
    if host.startswith("internal."):
        raise FetchError("bad_url", "That address does not point to a public website.")
    return PUBLIC_IP


def fetcher_factory(
    pages: dict[str, tuple[int, str, str]], seen: list[httpx.Request] | None = None
) -> Callable[[str], Fetcher]:
    def make(host: str) -> Fetcher:
        return Fetcher(
            host,
            user_agent="test-agent",
            robots_token="storefront-assistant-demo",
            pause_s=0,
            transport=store_transport(pages, seen),
            resolver=public_resolver,
        )

    return make


# ------------------------------------------------------------ the API


@asynccontextmanager
async def open_client(
    tmp_path: Path, llm: Any = None, pages: dict[str, Any] | None = None, **overrides: Any
) -> AsyncIterator[AsyncClient]:
    app = create_app(
        make_settings(tmp_path, **overrides),
        llm=llm,
        fetcher_factory=fetcher_factory(pages if pages is not None else store_pages()),
    )
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        yield client


class Stream:
    """The parsed server-sent events of one streaming request."""

    def __init__(self, status: int, events: list[tuple[str, dict[str, Any]]], body: Any) -> None:
        self.status = status
        self.events = events
        self.body = body

    def all(self, kind: str) -> list[dict[str, Any]]:
        return [data for name, data in self.events if name == kind]

    def one(self, kind: str) -> dict[str, Any]:
        found = self.all(kind)
        assert found, f"no '{kind}' event in {[n for n, _ in self.events]}"
        return found[-1]

    @property
    def kinds(self) -> list[str]:
        return [name for name, _ in self.events]

    @property
    def nodes(self) -> list[str]:
        return [e["node"] for e in self.all("node_start")]


async def post_stream(
    client: AsyncClient, path: str, payload: dict[str, Any] | None = None
) -> Stream:
    events: list[tuple[str, dict[str, Any]]] = []
    async with client.stream("POST", path, json=payload or {}) as response:
        if response.status_code != 200:
            return Stream(response.status_code, [], json.loads(await response.aread()))
        name = ""
        async for line in response.aiter_lines():
            if line.startswith("event: "):
                name = line[7:]
            elif line.startswith("data: "):
                events.append((name, json.loads(line[6:])))
    return Stream(200, events, None)


async def chat(
    client: AsyncClient,
    message: str,
    *,
    store: str = "demo",
    conversation_id: str | None = None,
    lang: str = "en",
) -> Stream:
    payload: dict[str, Any] = {"store": store, "message": message, "lang": lang}
    if conversation_id:
        payload["conversation_id"] = conversation_id
    return await post_stream(client, "/api/chat", payload)
