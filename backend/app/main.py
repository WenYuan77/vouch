"""HTTP API.

``POST /api/stores`` reads a store and streams the build as server-sent events.
``POST /api/chat`` streams one turn: the graph's trace events as they happen,
then the reply with its receipt. The other endpoints serve configuration, the
store cards and each store's report card.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import aiosqlite
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from . import prompts
from .builder import DEMO_SLUG, Builder, fallback_starters, load_demo_store
from .catalog import Embedder, StoreIndex, cart_summary
from .config import EVAL_RESULTS_DIR, Settings, get_settings
from .fetch import FetchError, normalize_host
from .graph import GRAPH_NODES, build_graph
from .limits import BudgetGuard, RateLimiter
from .llm import LLMError, make_llm
from .report import ReportRunner
from .schemas import BuildRequest, ChatRequest
from .shopify import slug_for
from .store import Database, Stores

log = logging.getLogger("vouch")

SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


EXTENSION_ZIP = "downloads/vouch-extension.zip"


def _visitor(request: Request, settings: Settings) -> str:
    """A salted hash of the client address: enough to rate limit, not enough to identify."""
    address = (
        request.headers.get("fly-client-ip")
        or request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        or (request.client.host if request.client else "unknown")
    )
    return hashlib.sha256(f"{settings.ip_hash_salt}:{address}".encode()).hexdigest()[:16]


def product_card(p: dict[str, Any], demo: bool) -> dict[str, Any]:
    return {
        "handle": p["handle"],
        "title": p["title"],
        "type": p["type"],
        "price_min": p["price_min"],
        "price_max": p["price_max"],
        "compare_at": p["compare_at"],
        "available": p["available"],
        "image": p["image"],
        "url": None if demo else p["url"],
    }


_TITLE_SPLIT = re.compile(r"\s+[-|–—:]\s+|\s+\(")


def mentioned_products(reply: str, seen: dict[str, str], index: StoreIndex) -> list[dict[str, Any]]:
    """Products the reply names, in order of first mention, for the UI's cards.

    Only products the assistant looked up count. A title is matched in full,
    or by its leading part ("Wool Runner" of "Wool Runner - Natural Black")
    when no other looked-up product shares that part.
    """
    lowered = reply.lower()
    products = [index.by_handle[h] for h in seen if h in index.by_handle]
    stems: dict[str, list[str]] = {}
    for p in products:
        stem = _TITLE_SPLIT.split(p["title"].lower(), maxsplit=1)[0].strip()
        stems.setdefault(stem, []).append(p["handle"])
    found: list[tuple[int, str]] = []
    for p in products:
        position = lowered.find(p["title"].lower())
        if position < 0:
            stem = _TITLE_SPLIT.split(p["title"].lower(), maxsplit=1)[0].strip()
            if len(stem) >= 8 and len(stems[stem]) == 1:
                position = lowered.find(stem)
        if position >= 0:
            found.append((position, p["handle"]))
    demo = index.store.demo
    return [product_card(index.by_handle[h], demo) for _, h in sorted(found)[:4]]


def store_card(entry: dict[str, Any], settings: Settings, stores: Stores) -> dict[str, Any]:
    index: StoreIndex = entry["index"]
    store = index.store
    # A few products to show on the store page: one per product type, with pictures first.
    samples: list[dict[str, Any]] = []
    seen_types: set[str] = set()
    ranked = sorted(store.products, key=lambda p: (not p["available"], p["image"] is None))
    for p in ranked:
        if p["type"] not in seen_types:
            seen_types.add(p["type"])
            samples.append(product_card(p, store.demo))
    for p in ranked:
        if len(samples) >= 8:
            break
        if all(s["handle"] != p["handle"] for s in samples):
            samples.append(product_card(p, store.demo))
    report = entry["report"]
    return {
        "slug": store.slug,
        "host": store.host,
        "name": store.name,
        "currency": store.currency,
        "description": store.description,
        "demo": store.demo,
        "product_count": len(store.products),
        "product_total": store.product_total,
        "variant_count": sum(len(p["variants"]) for p in store.products),
        "built_at": entry["built_at"],
        "fresh": store.demo or stores.is_fresh(entry["built_at"], settings.store_ttl_hours),
        "policies": {topic: policy["url"] for topic, policy in store.policies.items()},
        "types": [{"name": name, "count": count} for name, count in index.types(6)],
        "starters": entry["starters"],
        "samples": samples[:8],
        "retrieval": index.mode,
        "report": report["summary"] if report else None,
    }


def create_app(
    settings: Settings | None = None, llm: Any = None, fetcher_factory: Any = None
) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        database = Database(settings.db_path)
        await database.open()
        checkpoint_db = await aiosqlite.connect(
            settings.db_path.with_name(settings.db_path.stem + "-checkpoints.db")
        )
        checkpointer = AsyncSqliteSaver(checkpoint_db)
        await checkpointer.setup()

        client = llm or (make_llm(settings) if settings.live else None)
        embedder = Embedder(settings)
        stores = Stores(database, embedder)
        budget = BudgetGuard(settings.daily_budget_usd, await database.spend_today())

        # The bundled sample store is rebuilt from its fixture on every start, so
        # a change to the fixture or to the normaliser shows up immediately.
        demo = load_demo_store()
        demo_index = StoreIndex(demo, embedder)
        saved = await database.load_store(demo.slug)
        if saved and saved["store"] == demo and saved["matrix"] is not None:
            # Same fixture as last time: keep its vectors, so that starting up does
            # not wait on the embedding model. The model is warmed below instead.
            matrix = saved["matrix"]
        else:
            matrix = embedder.embed(demo_index.documents())
        await stores.put(demo, matrix, fallback_starters(demo_index), keep=settings.max_stores)

        app.state.settings = settings
        app.state.database = database
        app.state.stores = stores
        app.state.llm = client
        app.state.budget = budget
        app.state.graph = build_graph(
            llm=client, settings=settings, index_for=stores.index, checkpointer=checkpointer
        )
        app.state.builder = Builder(
            stores=stores,
            settings=settings,
            embedder=embedder,
            llm=client,
            budget=budget,
            fetcher_factory=fetcher_factory,
        )
        app.state.reports = ReportRunner(app)
        app.state.rate_limiter = RateLimiter(
            settings.rate_limit_per_minute, settings.rate_limit_per_day
        )
        log.info(
            "Vouch ready: model=%s search=%s",
            settings.agent_model if client else "none",
            demo_index.mode if matrix is None else "hybrid",
        )

        async def forget() -> None:
            """Keeps the promise the privacy page makes: old conversations are erased."""
            while True:
                try:
                    days = settings.conversation_retention_days
                    for conversation_id in await database.forget_old_conversations(days):
                        await checkpointer.adelete_thread(conversation_id)
                except Exception:
                    log.exception("retention sweep failed")
                await asyncio.sleep(6 * 3600)

        sweeper = asyncio.create_task(forget())
        # Load the embedding model off the request path, so the first question
        # after a restart does not pay for it.
        warm = asyncio.create_task(asyncio.to_thread(embedder.embed, ["warm up"]))
        try:
            yield
        finally:
            sweeper.cancel()
            warm.cancel()
            await database.close()
            await checkpoint_db.close()

    app = FastAPI(title="Vouch", version="0.1.0", lifespan=lifespan)
    if settings.cors_origins or settings.cors_extensions:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
            # An extension's origin is its 32-letter id. Any extension may call this
            # API, as any website visitor or script already can.
            allow_origin_regex=r"chrome-extension://[a-p]{32}"
            if settings.cors_extensions
            else None,
            allow_methods=["GET", "POST"],
            allow_headers=["content-type"],
        )

    def require_model() -> None:
        if app.state.llm is None:
            raise HTTPException(
                503,
                detail={
                    "code": "no_model",
                    "message": "No model credentials are configured on this server.",
                },
            )
        if app.state.budget.exhausted:
            raise HTTPException(
                429,
                detail={
                    "code": "budget_exhausted",
                    "message": "Today's demo budget is used up. It resets at midnight UTC.",
                },
            )

    async def require_store(slug: str) -> dict[str, Any]:
        entry = await app.state.stores.get(slug.strip().lower())
        if entry is None:
            raise HTTPException(
                404, detail={"code": "no_store", "message": "That store has not been built yet."}
            )
        return entry

    # ------------------------------------------------------------ routes

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        return {"ok": True, "live": app.state.llm is not None}

    @app.get("/api/config")
    async def config() -> dict[str, Any]:
        return {
            "live": app.state.llm is not None,
            "agent_model": settings.agent_model,
            "checker_model": settings.checker_model,
            "prompt_version": prompts.PROMPT_VERSION,
            "checker_version": prompts.CHECKER_VERSION,
            "demo_slug": DEMO_SLUG,
            "graph_nodes": GRAPH_NODES,
            "limits": {
                "max_message_chars": settings.max_message_chars,
                "max_turns": settings.max_turns_per_conversation,
                "max_products": settings.max_products,
            },
            "budget_exhausted": app.state.llm is not None and app.state.budget.exhausted,
            "retention_days": settings.conversation_retention_days,
            # The extension, zipped beside the site when the image is built.
            "extension_zip": (settings.frontend_dist / EXTENSION_ZIP).is_file(),
        }

    @app.get("/api/calibration")
    async def calibration() -> dict[str, Any]:
        """The last offline run of the checker's calibration set, as it was written to disk."""
        path = EVAL_RESULTS_DIR / "checker-latest.json"
        try:
            saved = json.loads(path.read_text())
        except (OSError, ValueError):
            raise HTTPException(
                404, detail={"code": "not_run", "message": "The calibration has not been run."}
            ) from None
        meta, summary = saved["meta"], saved["summary"]
        return {
            "ran_at": meta["ran_at"],
            "checker_model": meta["checker_model"],
            "checker_version": meta["checker_version"],
            # False when the rules have changed since the numbers were measured.
            "current": meta["checker_version"] == prompts.CHECKER_VERSION
            and meta["checker_model"] == settings.checker_model,
            "repeats": meta["repeats"],
            "drafts": summary["drafts"],
            "planted_errors": summary["planted_errors"],
            "caught": summary["caught"],
            "clean_drafts": summary["clean_drafts"],
            "false_alarms": summary["false_alarms"],
        }

    @app.get("/api/stores")
    async def list_stores() -> dict[str, Any]:
        database: Database = app.state.database
        return {"stores": await database.recent_stores(12), "totals": await database.totals()}

    @app.get("/api/stores/{slug}")
    async def get_store(slug: str) -> dict[str, Any]:
        return store_card(await require_store(slug), settings, app.state.stores)

    @app.get("/api/stores/{slug}/products/{handle}")
    async def get_product(slug: str, handle: str) -> dict[str, Any]:
        """One product as a card. The extension uses it to show which page it thinks you are on."""
        index: StoreIndex = (await require_store(slug))["index"]
        product = index.get(handle)
        if product is None:
            raise HTTPException(
                404, detail={"code": "no_product", "message": "This store has no such product."}
            )
        return product_card(product, index.store.demo)

    @app.post("/api/stores")
    async def build_store(body: BuildRequest, request: Request) -> StreamingResponse:
        database: Database = app.state.database
        builder: Builder = app.state.builder
        visitor = _visitor(request, settings)
        try:
            host = normalize_host(body.url)
        except FetchError as exc:
            raise HTTPException(422, detail={"code": exc.code, "message": exc.message}) from exc
        slug = slug_for(host)

        async def cached() -> AsyncIterator[str]:
            yield _sse("ready", {"slug": slug, "cached": True})

        built_at = await database.store_built_at(slug)
        if built_at and app.state.stores.is_fresh(built_at, settings.store_ttl_hours):
            return StreamingResponse(cached(), media_type="text/event-stream", headers=SSE_HEADERS)

        if builder.running(slug) is None:
            if await database.builds_last_day(visitor) >= settings.builds_per_visitor_per_day:
                raise HTTPException(
                    429,
                    detail={
                        "code": "build_limit",
                        "message": "You have built as many stores as this demo allows per day. "
                        "The ones already built are still open.",
                    },
                )
            if await database.builds_last_day() >= settings.builds_per_day:
                raise HTTPException(
                    429,
                    detail={
                        "code": "build_limit_global",
                        "message": "This demo has read as many stores as it allows per day. "
                        "The ones already built are still open.",
                    },
                )
        job = builder.start(host, visitor)

        async def follow() -> AsyncIterator[str]:
            async for event in job.follow():
                name = event["event"]
                yield _sse(name, {k: v for k, v in event.items() if k != "event"})

        return StreamingResponse(follow(), media_type="text/event-stream", headers=SSE_HEADERS)

    @app.post("/api/chat")
    async def chat(body: ChatRequest, request: Request) -> StreamingResponse:
        database: Database = app.state.database
        visitor = _visitor(request, settings)

        message = body.message.strip()
        if not message:
            raise HTTPException(422, detail={"code": "empty", "message": "Say something first."})
        if len(message) > settings.max_message_chars:
            raise HTTPException(
                413,
                detail={
                    "code": "too_long",
                    "message": f"Keep it under {settings.max_message_chars} characters.",
                },
            )
        require_model()
        entry = await require_store(body.store)
        slug = entry["index"].store.slug
        retry_after = app.state.rate_limiter.check(visitor)
        if retry_after is not None:
            raise HTTPException(
                429,
                detail={
                    "code": "rate_limited",
                    "message": "You're going faster than this demo can afford. Give it a moment.",
                    "retry_after": retry_after,
                },
            )

        # A conversation is pinned to the visitor and the store it started with.
        conversation_id = body.conversation_id
        turn_index = 0
        if conversation_id:
            existing = await database.conversation(conversation_id)
            if existing and (existing["visitor"] != visitor or existing["store"] != slug):
                conversation_id = None
            elif existing:
                turn_index = existing["turns"]
        if turn_index >= settings.max_turns_per_conversation:
            raise HTTPException(
                409,
                detail={
                    "code": "conversation_full",
                    "message": "This conversation has reached its turn limit. Start a new one.",
                },
            )
        conversation_id = conversation_id or uuid.uuid4().hex
        await database.touch_store(slug)

        async def stream() -> AsyncIterator[str]:
            async for event, data in run_turn(
                app,
                slug=slug,
                message=message,
                conversation_id=conversation_id,
                turn_index=turn_index,
                visitor=visitor,
                lang=body.lang,
                viewing=body.viewing,
            ):
                yield _sse(event, data)

        return StreamingResponse(stream(), media_type="text/event-stream", headers=SSE_HEADERS)

    # ------------------------------------------------------- report card

    @app.get("/api/stores/{slug}/report")
    async def get_report(slug: str) -> dict[str, Any]:
        entry = await require_store(slug)
        return {"report": entry["report"], "running": app.state.reports.running(slug)}

    @app.post("/api/stores/{slug}/report")
    async def run_report(slug: str, request: Request) -> StreamingResponse:
        entry = await require_store(slug)
        slug = entry["index"].store.slug
        runner: ReportRunner = app.state.reports
        if entry["report"] is None and not runner.running(slug):
            require_model()
            retry_after = app.state.rate_limiter.check(_visitor(request, settings))
            if retry_after is not None:
                raise HTTPException(
                    429,
                    detail={
                        "code": "rate_limited",
                        "message": "You're going faster than this demo can afford. "
                        "Give it a moment.",
                        "retry_after": retry_after,
                    },
                )

        async def follow() -> AsyncIterator[str]:
            async for event in runner.follow(slug, _visitor(request, settings)):
                name = event["event"]
                yield _sse(name, {k: v for k, v in event.items() if k != "event"})

        return StreamingResponse(follow(), media_type="text/event-stream", headers=SSE_HEADERS)

    # ------------------------------------------------- static front end

    dist = settings.frontend_dist
    if dist.exists():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        async def spa(path: str) -> FileResponse:
            candidate = (dist / path).resolve()
            if path and candidate.is_file() and candidate.is_relative_to(dist.resolve()):
                return FileResponse(candidate)
            return FileResponse(dist / "index.html")

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, exc: HTTPException) -> JSONResponse:
        detail = (
            exc.detail
            if isinstance(exc.detail, dict)
            else {"code": "error", "message": str(exc.detail)}
        )
        return JSONResponse(detail, status_code=exc.status_code)

    return app


async def run_turn(
    app: FastAPI,
    *,
    slug: str,
    message: str,
    conversation_id: str,
    turn_index: int,
    visitor: str,
    lang: str,
    source: str = "chat",
    viewing: str | None = None,
) -> AsyncIterator[tuple[str, dict[str, Any]]]:
    """Run one turn through the graph, yielding ``(event, data)`` pairs.

    Used by the chat endpoint and by the report card, which asks its test
    questions through exactly the same path a visitor's message takes.
    """
    settings: Settings = app.state.settings
    database: Database = app.state.database
    index: StoreIndex = app.state.stores.index(slug)
    config = {"configurable": {"thread_id": conversation_id}}
    t0 = time.time()

    yield "meta", {"conversation_id": conversation_id, "turn_index": turn_index, "store": slug}

    try:
        async for event in app.state.graph.astream(
            {"user_message": message, "store": slug, "lang": lang, "t0": t0, "viewing": viewing},
            config,
            stream_mode="custom",
        ):
            yield event["type"], event
        state = (await app.state.graph.aget_state(config)).values
    except LLMError as exc:
        yield "error", {"code": exc.code, "message": exc.message}
        return
    except Exception:
        log.exception("turn failed")
        yield "error", {"code": "internal", "message": "Something went wrong on our side."}
        return

    reply: str = state["reply"]
    receipt: dict[str, Any] = state["check"]
    latency_ms = round((time.time() - t0) * 1000)
    spans = state["spans"]
    tokens_in = sum(s.get("tokens_in", 0) for s in spans)
    tokens_out = sum(s.get("tokens_out", 0) for s in spans)
    cost = sum(s.get("cost_usd", 0.0) for s in spans)
    receipt = {
        **receipt,
        "flags": state["input_flags"],
        "tools": [
            {"name": t["name"], "summary": t["summary"], "is_error": t["is_error"]}
            for t in state["tool_log"]
        ],
        "latency_ms": latency_ms,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "cost_usd": cost,
    }
    yield (
        "reply",
        {
            "text": reply,
            "blocked": state["blocked"],
            "products": mentioned_products(reply, state["seen"], index),
            "cart": cart_summary(state["cart"], index.store),
            "receipt": receipt,
        },
    )

    try:
        await database.save_turn(
            {
                "conversation_id": conversation_id,
                "turn_index": turn_index,
                "visitor": visitor,
                "store": slug,
                "lang": lang,
                "source": source,
                "user_message": message,
                "reply": reply,
                "status": receipt["status"],
                "claims": len(receipt["claims"]),
                "caught": len(receipt["caught"]),
                "tool_calls": len(state["tool_log"]),
                "latency_ms": latency_ms,
                "tokens_in": tokens_in,
                "tokens_out": tokens_out,
                "cost_usd": cost,
                "agent_model": settings.agent_model,
                "checker_model": settings.checker_model,
                "prompt_version": prompts.prompt_version(lang),
                "checker_version": prompts.checker_version(lang),
                "receipt": receipt,
                "spans": spans,
            }
        )
        app.state.budget.add(cost)
        await database.add_spend(cost)
    except Exception:
        log.exception("could not persist turn")

    yield (
        "done",
        {
            "latency_ms": latency_ms,
            "turns_left": settings.max_turns_per_conversation - turn_index - 1,
        },
    )


app = create_app()
