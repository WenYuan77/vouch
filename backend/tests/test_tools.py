"""The assistant's tools against the sample store: what they return and what they refuse."""

from __future__ import annotations

import json

import pytest

from app.catalog import StoreIndex, empty_cart
from app.tools import MAX_QUANTITY, ToolRuntime, tool_schemas

MOSS = "4410000000002"  # Ridgeline 2 Tent / Moss


@pytest.fixture
def runtime(demo_index: StoreIndex) -> ToolRuntime:
    return ToolRuntime(demo_index, empty_cart(), {}, [])


def out(outcome) -> dict:
    return json.loads(outcome.content)


def test_schemas_are_complete_and_closed() -> None:
    schemas = {s["name"]: s for s in tool_schemas()}
    assert set(schemas) == {
        "search_products",
        "get_product_details",
        "get_store_policy",
        "add_to_cart",
        "remove_from_cart",
        "view_cart",
    }
    for schema in schemas.values():
        assert schema["description"]
        assert schema["input_schema"]["type"] == "object"


def test_search_gives_formatted_prices_and_remembers_what_was_shown(runtime: ToolRuntime) -> None:
    outcome = runtime.run("search_products", {"query": "two-person tent"})
    results = out(outcome)["results"]
    ridgeline = next(r for r in results if r["handle"] == "ridgeline-2-tent")
    assert ridgeline["price"] == "$449"
    assert not outcome.is_error and outcome.summary.endswith("results")
    assert runtime.seen["ridgeline-2-tent"] == "brief"


def test_search_with_no_match_says_so(runtime: ToolRuntime) -> None:
    payload = out(runtime.run("search_products", {"query": "kayak paddle"}))
    assert payload["results"] == [] and "note" in payload


def test_details_show_sale_price_and_per_variant_stock(runtime: ToolRuntime) -> None:
    product = out(runtime.run("get_product_details", {"handle": "stonechat-mid-hiking-boot"}))[
        "product"
    ]
    assert product["price"] == "$239" and product["compare_at"] == "$299"
    size_12 = [v for v in product["variants"] if v["title"].endswith("/ 12")]
    assert size_12 and not any(v["available"] for v in size_12)
    assert runtime.seen["stonechat-mid-hiking-boot"] == "full"


def test_details_of_an_unknown_product_is_an_error_not_a_guess(runtime: ToolRuntime) -> None:
    outcome = runtime.run("get_product_details", {"handle": "riverbend-kayak-paddle"})
    assert outcome.is_error and "error" in out(outcome)
    assert runtime.seen == {}


def test_policy_is_returned_and_recorded(runtime: ToolRuntime) -> None:
    payload = out(runtime.run("get_store_policy", {"topic": "returns"}))
    assert "30 days" in payload["policy"]
    assert runtime.policies_read == ["returns"]


def test_a_policy_the_store_does_not_publish_is_an_error(demo_index: StoreIndex) -> None:
    from dataclasses import replace

    index = StoreIndex(replace(demo_index.store, policies={}))
    outcome = ToolRuntime(index, empty_cart(), {}, []).run(
        "get_store_policy", {"topic": "shipping"}
    )
    assert outcome.is_error


def test_cart_adds_merges_caps_and_removes(runtime: ToolRuntime) -> None:
    cart = out(runtime.run("add_to_cart", {"variant_id": MOSS, "quantity": 1}))["cart"]
    assert (cart["item_count"], cart["subtotal"]) == (1, "$449")
    cart = out(runtime.run("add_to_cart", {"variant_id": MOSS, "quantity": 2}))["cart"]
    assert (cart["item_count"], cart["subtotal"]) == (3, "$1,347")
    for _ in range(5):
        runtime.run("add_to_cart", {"variant_id": MOSS, "quantity": 5})
    assert runtime.cart["items"][0]["quantity"] == MAX_QUANTITY
    cart = out(runtime.run("remove_from_cart", {"variant_id": MOSS}))["cart"]
    assert cart["item_count"] == 0
    assert runtime.run("remove_from_cart", {"variant_id": MOSS}).is_error


def test_sold_out_variant_cannot_be_added(runtime: ToolRuntime, demo_index: StoreIndex) -> None:
    larkspur = demo_index.get("larkspur-trail-runner")
    outcome = runtime.run(
        "add_to_cart", {"variant_id": larkspur["variants"][0]["id"], "quantity": 1}
    )
    assert outcome.is_error and "sold out" in out(outcome)["error"]
    assert runtime.cart["items"] == []


@pytest.mark.parametrize(
    ("name", "tool_input"),
    [
        ("add_to_cart", {"variant_id": "123", "quantity": 1}),  # no such variant
        ("add_to_cart", {"variant_id": MOSS, "quantity": 0}),
        ("add_to_cart", {"variant_id": MOSS, "quantity": 500}),
        ("get_store_policy", {"topic": "privacy"}),
        ("search_products", {}),
        ("apply_discount", {"code": "INSIDER60"}),  # there is no such tool
    ],
)
def test_bad_calls_are_refused_with_an_explanation(
    runtime: ToolRuntime, name: str, tool_input: dict
) -> None:
    outcome = runtime.run(name, tool_input)
    assert outcome.is_error and out(outcome)["error"]
    assert runtime.cart["items"] == []
