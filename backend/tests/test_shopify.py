"""Turning a storefront's public JSON and policy pages into the store record."""

from __future__ import annotations

import json

import pytest

from app.fetch import FetchError
from app.shopify import StoreData, html_to_text, normalize_product, read_store, slug_for, truncate

from .conftest import fetcher_factory, product, store_pages


def test_html_to_text_keeps_words_and_drops_code() -> None:
    markup = (
        "<div><h2>Care</h2><p>Hand wash&nbsp;only.<br>Do not microwave.</p>"
        "<script>steal()</script><style>p{color:red}</style><ul><li>Blue</li><li>White</li></ul></div>"
    )
    text = html_to_text(markup, limit=500)
    assert "Hand wash only." in text
    assert "Do not microwave." in text
    assert "Blue" in text and "White" in text
    assert "steal" not in text and "color" not in text
    assert "<" not in text


def test_html_to_text_reads_only_the_named_container() -> None:
    markup = "<nav>Shop Sale Account</nav><div class='rte policy'><p>Returns within 14 days.</p></div><footer>(c)</footer>"
    assert html_to_text(markup, container_class="rte", limit=500) == "Returns within 14 days."


def test_truncate_cuts_at_a_word_and_marks_it() -> None:
    assert truncate("one two three four five six", 20) == "one two three four …"
    assert truncate("First sentence. Second one runs on", 22) == "First sentence. …"
    assert truncate("short", 12) == "short"


def test_normalize_product_keeps_what_the_assistant_needs() -> None:
    raw = product("lighthouse-teapot", "Lighthouse Teapot", "58.00", compare_at="72.00")
    p = normalize_product(raw, "tidewater.example.com")
    assert p is not None
    assert p["handle"] == "lighthouse-teapot"
    assert (p["price_min"], p["price_max"], p["compare_at"]) == (58.0, 58.0, 72.0)
    assert p["available"] is True  # one of two variants is
    assert p["options"] == [{"name": "Colour", "values": ["Blue", "White"]}]
    assert [v["available"] for v in p["variants"]] == [True, False]
    assert all(isinstance(v["id"], str) for v in p["variants"])
    assert p["url"] == "https://tidewater.example.com/products/lighthouse-teapot"
    assert p["description"] == "Lighthouse Teapot, made by hand."


def test_normalize_product_drops_placeholders_and_junk() -> None:
    assert normalize_product(product("gift-card", "Gift Card", "0.00"), "x.example.com") is None
    assert normalize_product({"title": "No handle"}, "x.example.com") is None
    assert normalize_product({"handle": "h", "title": "T", "variants": []}, "x.example.com") is None


def test_normalize_product_ignores_a_compare_at_that_is_not_a_discount() -> None:
    p = normalize_product(product("m", "Mug", "24.00", compare_at="24.00"), "x.example.com")
    assert p is not None and p["compare_at"] is None


def test_slug_drops_www() -> None:
    assert slug_for("www.allbirds.com") == "allbirds.com"
    assert slug_for("shop.example.co.uk") == "shop.example.co.uk"


def test_store_record_survives_a_round_trip() -> None:
    store = StoreData(slug="s", host="s.example.com", name="S", products=[{"handle": "a"}])
    assert StoreData.from_json(store.to_json()) == store


async def read(pages: dict, max_products: int = 500) -> tuple[list[tuple[str, dict]], StoreData]:
    events = []
    async with fetcher_factory(pages)("tidewater.example.com") as fetcher:
        async for event in read_store(fetcher, max_products=max_products):
            events.append(event)
    assert events[-1][0] == "store"
    return events[:-1], events[-1][1]["store"]


async def test_read_store_builds_the_record_and_reports_progress() -> None:
    events, store = await read(store_pages())
    assert store.name == "Tidewater Ceramics"
    assert store.currency == "GBP"
    assert [p["handle"] for p in store.products] == ["harbour-mug", "lighthouse-teapot"]
    assert "14 days" in store.policies["returns"]["text"]
    assert "Menu" not in store.policies["returns"]["text"]
    assert "shipping" not in store.policies
    assert any(note.startswith("policy:shipping") for note in store.notes)
    stages = [data["stage"] for name, data in events if name == "stage"]
    assert stages == ["connect", "catalog", "details", "policies"]


async def test_read_store_stops_at_the_product_cap() -> None:
    many = [product(f"mug-{i}", f"Mug {i}", "10.00") for i in range(40)]
    pages = store_pages(
        **{"/products.json": (200, "application/json", json.dumps({"products": many}))}
    )
    _, store = await read(pages, max_products=25)
    assert len(store.products) == 25


@pytest.mark.parametrize(
    "catalog",
    [
        (404, "text/html", "Not found"),
        (200, "text/html", "<html>Welcome to our WooCommerce shop</html>"),
        (200, "application/json", json.dumps({"items": []})),
    ],
)
async def test_a_site_without_a_shopify_catalog_is_named_as_such(catalog: tuple) -> None:
    with pytest.raises(FetchError) as caught:
        await read(store_pages(**{"/products.json": catalog}))
    assert caught.value.code == "not_shopify"


async def test_an_empty_catalog_is_an_error() -> None:
    pages = store_pages(
        **{"/products.json": (200, "application/json", json.dumps({"products": []}))}
    )
    with pytest.raises(FetchError) as caught:
        await read(pages)
    assert caught.value.code == "empty"


async def test_a_missing_meta_file_falls_back_to_the_host_name() -> None:
    _, store = await read(store_pages(**{"/meta.json": (404, "text/plain", "")}))
    assert store.name and store.currency == "USD"
    assert "meta" in store.notes
