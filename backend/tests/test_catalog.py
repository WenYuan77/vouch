"""Search over a store's catalog, money formatting, and the cart's checkout link."""

from __future__ import annotations

from dataclasses import replace

from app.catalog import StoreIndex, cart_summary, empty_cart, money, product_document, tokenize
from app.shopify import StoreData
from app.tools import ToolRuntime


def titles(results: list[dict]) -> list[str]:
    return [p["title"] for p in results]


def test_search_finds_products_by_what_they_are(demo_index: StoreIndex) -> None:
    assert "Ridgeline 2 Tent" in titles(demo_index.search("two-person tent"))
    assert "Lodestar 600 Headlamp" in titles(demo_index.search("headlamp for night running"))
    assert titles(demo_index.search("Nook Camp Pillow"))[0] == "Nook Camp Pillow"


def test_search_returns_nothing_for_things_the_store_does_not_sell(demo_index: StoreIndex) -> None:
    assert demo_index.search("kayak paddle") == []
    assert demo_index.search("laptop charger") == []
    assert demo_index.search("") == []


def test_search_filters_by_price_and_stock(demo_index: StoreIndex) -> None:
    cheap = demo_index.search("tent", max_price=400)
    assert cheap and all(p["price_min"] <= 400 for p in cheap)
    assert "Corrie 2 Alpine Tent" not in titles(cheap)
    in_stock = demo_index.search("trail running shoes", in_stock_only=True)
    assert all(p["available"] for p in in_stock)
    assert "Larkspur Trail Runner" not in titles(in_stock)
    assert "Larkspur Trail Runner" in titles(demo_index.search("trail running shoes"))


def test_search_works_in_a_catalog_of_two_products() -> None:
    # A word found in exactly half the products scores zero in BM25; it must still match.
    def item(handle: str, title: str) -> dict:
        return {
            "handle": handle,
            "title": title,
            "vendor": "",
            "type": "",
            "tags": [],
            "description": "",
            "options": [],
            "variants": [],
            "price_min": 10.0,
            "available": True,
        }

    index = StoreIndex(
        StoreData(
            slug="s",
            host="s.example.com",
            name="S",
            products=[item("harbour-mug", "Harbour Mug"), item("teapot", "Lighthouse Teapot")],
        )
    )
    assert titles(index.search("mug")) == ["Harbour Mug"]
    assert titles(index.search("do you have a teapot?")) == ["Lighthouse Teapot"]
    assert index.search("kayak") == []


def test_search_respects_the_result_limit(demo_index: StoreIndex) -> None:
    assert len(demo_index.search("tent", k=3)) == 3


def test_lookup_by_handle_accepts_a_pasted_url(demo_index: StoreIndex) -> None:
    assert demo_index.get("ridgeline-2-tent")["title"] == "Ridgeline 2 Tent"
    assert demo_index.get("/products/Ridgeline-2-Tent/")["title"] == "Ridgeline 2 Tent"
    assert demo_index.get("no-such-thing") is None


def test_every_variant_is_addressable(demo_index: StoreIndex) -> None:
    variants = sum(len(p["variants"]) for p in demo_index.store.products)
    assert len(demo_index.by_variant) == variants
    product, variant = demo_index.by_variant["4410000000002"]
    assert (product["title"], variant["title"]) == ("Ridgeline 2 Tent", "Moss")


def test_tokenize_drops_stop_words_and_punctuation() -> None:
    assert tokenize("Do you have a Two-Person TENT?") == ["two", "person", "tent"]


def test_product_document_carries_the_searchable_facts(demo_index: StoreIndex) -> None:
    document = product_document(demo_index.get("ridgeline-2-tent"))
    assert "Ridgeline 2 Tent" in document and "Moss" in document


def test_money_reads_like_a_price_tag() -> None:
    assert money(449, "USD") == "$449"
    assert money(36.5, "USD") == "$36.50"
    assert money(1200, "GBP") == "£1,200"
    assert money(1200, "JPY") == "1,200 JPY"


def test_cart_link_opens_the_same_cart_on_the_store(demo_index: StoreIndex) -> None:
    # The same catalog, as if it were a real store rather than the bundled sample.
    real = StoreIndex(replace(demo_index.store, demo=False, host="kairn.example.com"))
    runtime = ToolRuntime(real, empty_cart(), {}, [])
    runtime.run("add_to_cart", {"variant_id": "4410000000002", "quantity": 1})
    runtime.run("add_to_cart", {"variant_id": "4410000000018", "quantity": 2})
    summary = cart_summary(runtime.cart, real.store)
    assert (
        summary["checkout_url"] == "https://kairn.example.com/cart/4410000000002:1,4410000000018:2"
    )
    assert (summary["item_count"], summary["subtotal"]) == (3, 527.0)


def test_sample_store_and_empty_cart_have_no_checkout_link(demo_index: StoreIndex) -> None:
    runtime = ToolRuntime(demo_index, empty_cart(), {}, [])
    assert cart_summary(runtime.cart, demo_index.store)["checkout_url"] is None
    runtime.run("add_to_cart", {"variant_id": "4410000000002", "quantity": 1})
    assert cart_summary(runtime.cart, demo_index.store)["checkout_url"] is None
