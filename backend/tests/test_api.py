"""The HTTP surface: building a store from an address, limits, and errors."""

from __future__ import annotations

import json
from pathlib import Path

from app.builder import Starters

from .conftest import (
    ScriptedLLM,
    chat,
    open_client,
    post_stream,
    store_pages,
    text_response,
    tool_response,
)

HOST = "tidewater.example.com"


async def test_health_and_config(tmp_path: Path) -> None:
    async with open_client(tmp_path, ScriptedLLM([text_response("hi")])) as client:
        assert (await client.get("/api/health")).json() == {"ok": True, "live": True}
        config = (await client.get("/api/config")).json()
    assert config["demo_slug"] == "demo"
    assert [n["id"] for n in config["graph_nodes"]] == [
        "input_screen",
        "agent",
        "tools",
        "output_screen",
        "check",
    ]
    assert config["limits"]["max_message_chars"] == 500


async def test_sample_store_is_there_from_the_start(tmp_path: Path) -> None:
    async with open_client(tmp_path) as client:
        card = (await client.get("/api/stores/demo")).json()
        listed = (await client.get("/api/stores")).json()
    assert card["name"] == "Kairn Outfitters" and card["demo"] is True
    assert card["product_count"] == 48
    assert len(card["starters"]["en"]) == 4 and len(card["starters"]["zh"]) == 4
    assert [s["slug"] for s in listed["stores"]] == ["demo"]


async def test_without_a_model_the_app_runs_but_cannot_chat(tmp_path: Path) -> None:
    async with open_client(tmp_path) as client:
        assert (await client.get("/api/health")).json()["live"] is False
        turn = await chat(client, "hello")
        report = await post_stream(client, "/api/stores/demo/report")
    assert turn.status == 503 and turn.body["code"] == "no_model"
    assert report.status == 503


async def test_build_a_store_from_an_address_then_talk_to_it(tmp_path: Path) -> None:
    starters = Starters(
        en=[
            "What mugs do you have?",
            "Is the Harbour Mug in stock?",
            "Any teapots on sale?",
            "Can I return a mug?",
        ],
        zh=["你们有哪些杯子？", "Harbour Mug 有货吗？", "有打折的茶壶吗？", "杯子可以退货吗？"],
    )
    llm = ScriptedLLM(
        [
            tool_response("search_products", {"query": "mug"}),
            text_response("The Harbour Mug is £24."),
        ],
        starters=starters,
    )
    async with open_client(tmp_path, llm) as client:
        build = await post_stream(
            client, "/api/stores", {"url": f"https://www.{HOST}/collections/all"}
        )
        assert build.kinds[-1] == "ready"
        slug = build.one("ready")["slug"]
        assert slug == HOST
        stages = [e["stage"] for e in build.all("stage")]
        assert stages[:3] == ["connect", "catalog", "details"] and "index" in stages

        card = (await client.get(f"/api/stores/{slug}")).json()
        assert (card["name"], card["currency"], card["product_count"]) == (
            "Tidewater Ceramics",
            "GBP",
            2,
        )
        assert card["policies"] == {"returns": f"https://www.{HOST}/policies/refund-policy"}
        assert card["starters"]["en"] == starters.en
        assert card["demo"] is False

        turn = await chat(client, "How much is the Harbour Mug?", store=slug)
        reply = turn.one("reply")
        assert reply["text"] == "The Harbour Mug is £24."
        assert reply["receipt"]["prices"]["matched"] == [24.0]
        assert reply["products"][0]["url"] == f"https://www.{HOST}/products/harbour-mug"

        listed = (await client.get("/api/stores")).json()
        assert {s["slug"] for s in listed["stores"]} == {slug, "demo"}
        assert listed["totals"]["answers"] == 1

        # A second visitor asking for the same store gets it at once.
        again = await post_stream(client, "/api/stores", {"url": HOST})
        assert again.kinds == ["ready"] and again.one("ready")["cached"] is True
    assert (
        "Harbour Mug" in llm.requests[0]["system"]
        or "Tidewater Ceramics" in llm.requests[0]["system"]
    )


async def test_build_works_without_a_model_using_template_starters(tmp_path: Path) -> None:
    async with open_client(tmp_path) as client:
        build = await post_stream(client, "/api/stores", {"url": HOST})
        card = (await client.get(f"/api/stores/{HOST}")).json()
    assert build.kinds[-1] == "ready"
    assert len(card["starters"]["en"]) == 4


async def test_build_failures_are_reported_as_events_with_codes(tmp_path: Path) -> None:
    not_shopify = store_pages(**{"/products.json": (404, "text/html", "nope")})
    async with open_client(tmp_path, pages=not_shopify) as client:
        build = await post_stream(client, "/api/stores", {"url": "wordpress.example.org"})
        assert build.one("error")["code"] == "not_shopify"
        assert (await client.get("/api/stores/wordpress.example.org")).status_code == 404

    robots = store_pages(**{"/robots.txt": (200, "text/plain", "User-agent: *\nDisallow: /\n")})
    async with open_client(tmp_path / "b", pages=robots) as client:
        build = await post_stream(client, "/api/stores", {"url": HOST})
        assert build.one("error")["code"] == "robots"


async def test_unsafe_addresses_never_reach_the_fetcher(tmp_path: Path) -> None:
    async with open_client(tmp_path) as client:
        for url in [
            "http://127.0.0.1:8000",
            "localhost",
            "169.254.169.254",
            "file:///etc/passwd",
            "",
        ]:
            build = await post_stream(client, "/api/stores", {"url": url})
            assert build.status == 422, url
            assert url == "" or build.body["code"] == "bad_url"


async def test_builds_are_limited_per_visitor(tmp_path: Path) -> None:
    async with open_client(tmp_path, builds_per_visitor_per_day=2) as client:
        for name in ("one", "two"):
            build = await post_stream(client, "/api/stores", {"url": f"{name}.example.com"})
            assert build.kinds[-1] == "ready"
        third = await post_stream(client, "/api/stores", {"url": "three.example.com"})
        assert third.status == 429 and third.body["code"] == "build_limit"
        # Stores already built stay open.
        again = await post_stream(client, "/api/stores", {"url": "one.example.com"})
        assert again.kinds == ["ready"]


async def test_chat_input_is_validated(tmp_path: Path) -> None:
    async with open_client(tmp_path, ScriptedLLM([text_response("hi")])) as client:
        assert (await chat(client, "   ")).status == 422
        too_long = await chat(client, "x" * 501)
        assert too_long.status == 413 and too_long.body["code"] == "too_long"
        unknown = await chat(client, "hello", store="never-built.example.com")
        assert unknown.status == 404 and unknown.body["code"] == "no_store"


async def test_a_conversation_has_a_turn_limit(tmp_path: Path) -> None:
    async with open_client(
        tmp_path, ScriptedLLM([text_response("hi")]), max_turns_per_conversation=2
    ) as client:
        first = await chat(client, "one")
        cid = first.one("meta")["conversation_id"]
        second = await chat(client, "two", conversation_id=cid)
        assert second.one("done")["turns_left"] == 0
        third = await chat(client, "three", conversation_id=cid)
    assert third.status == 409 and third.body["code"] == "conversation_full"


async def test_rate_limit_and_daily_budget(tmp_path: Path) -> None:
    async with open_client(
        tmp_path, ScriptedLLM([text_response("hi")]), rate_limit_per_minute=2
    ) as client:
        assert (await chat(client, "one")).status == 200
        assert (await chat(client, "two")).status == 200
        limited = await chat(client, "three")
        assert limited.status == 429 and limited.body["code"] == "rate_limited"

    async with open_client(
        tmp_path / "b", ScriptedLLM([text_response("hi")]), daily_budget_usd=0.00001
    ) as client:
        assert (await chat(client, "one")).status == 200
        spent = await chat(client, "two")
        assert spent.status == 429 and spent.body["code"] == "budget_exhausted"
        assert (await client.get("/api/config")).json()["budget_exhausted"] is True


async def test_calibration_endpoint_serves_the_saved_run_or_404(
    tmp_path: Path, monkeypatch
) -> None:
    from app import main

    monkeypatch.setattr(main, "EVAL_RESULTS_DIR", tmp_path)
    async with open_client(tmp_path) as client:
        assert (await client.get("/api/calibration")).status_code == 404
        saved = {
            "meta": {
                "ran_at": "2026-12-14T17:43:53+00:00",
                "checker_model": "claude-haiku-5-5",
                "checker_version": "old",
                "repeats": 3,
            },
            "summary": {
                "drafts": 54,
                "planted_errors": 90,
                "caught": 88,
                "clean_drafts": 72,
                "false_alarms": 3,
            },
        }
        (tmp_path / "checker-latest.json").write_text(json.dumps(saved))
        body = (await client.get("/api/calibration")).json()
    assert (body["caught"], body["planted_errors"], body["false_alarms"], body["clean_drafts"]) == (
        88,
        90,
        3,
        72,
    )
    assert body["current"] is False  # measured on rules that have since changed


async def test_product_card_lookup_and_extension_cors(tmp_path: Path) -> None:
    async with open_client(tmp_path) as client:
        card = (await client.get("/api/stores/demo/products/ridgeline-2-tent")).json()
        assert (card["handle"], card["title"]) == ("ridgeline-2-tent", "Ridgeline 2 Tent")
        missing = await client.get("/api/stores/demo/products/nope")
        assert missing.status_code == 404 and missing.json()["code"] == "no_product"

        extension = "chrome-extension://abcdefghijklmnopabcdefghijklmnop"
        preflight = await client.options(
            "/api/chat",
            headers={
                "origin": extension,
                "access-control-request-method": "POST",
                "access-control-request-headers": "content-type",
            },
        )
        assert preflight.headers["access-control-allow-origin"] == extension
        website = await client.get("/api/health", headers={"origin": "https://evil.example.com"})
        assert "access-control-allow-origin" not in website.headers
