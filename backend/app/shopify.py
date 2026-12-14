"""Reading a Shopify storefront's public catalog.

Every Shopify store publishes the same few read-only pages to any visitor:
``/products.json`` (the catalog), ``/meta.json`` (name and currency) and
``/policies/...`` (refund and shipping policy). This module turns them into
one normalised ``StoreData`` record. It needs no merchant access, which is
what makes a "paste a store address" demo possible, and it is also the limit
of what the assistant can know: no orders, no stock counts, no discount codes.

Everything read here is third-party text. It is treated as data from the
first line to the last: cleaned, truncated, and later handed to the model
inside tool results, never as instructions.
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import AsyncIterator
from dataclasses import asdict, dataclass, field
from html.parser import HTMLParser
from typing import Any

from .fetch import Fetcher, FetchError

PAGE_SIZE = 250
MAX_DESCRIPTION = 1400
MAX_POLICY = 6000
MAX_VARIANTS = 250
MAX_TAGS = 10
POLICY_PATHS = {"returns": "/policies/refund-policy", "shipping": "/policies/shipping-policy"}

# ------------------------------------------------------------------ html -> text

_BLOCK_TAGS = frozenset(
    [
        "p",
        "div",
        "br",
        "li",
        "ul",
        "ol",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "tr",
        "table",
        "section",
        "article",
        "blockquote",
        "hr",
    ]
)
_SKIP_TAGS = frozenset(
    ["script", "style", "noscript", "template", "svg", "iframe", "form", "nav", "header", "footer"]
)
_VOID_TAGS = frozenset(
    [
        "br",
        "hr",
        "img",
        "input",
        "meta",
        "link",
        "source",
        "area",
        "base",
        "col",
        "embed",
        "track",
        "wbr",
    ]
)


class _TextExtractor(HTMLParser):
    """Collects visible text. With ``container_class`` set, only text inside the
    first element carrying that class is kept."""

    def __init__(self, container_class: str | None = None) -> None:
        super().__init__(convert_charrefs=True)
        self.container_class = container_class
        self.parts: list[str] = []
        self._skip = 0
        self._depth = 0  # nesting depth inside the container; 0 = outside
        self._done = False

    @property
    def _capturing(self) -> bool:
        return not self._done and (self.container_class is None or self._depth > 0)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _VOID_TAGS:
            if tag in ("br", "hr") and self._capturing and not self._skip:
                self.parts.append("\n")
            return
        if self.container_class is not None and not self._done:
            if self._depth > 0:
                self._depth += 1
            elif self.container_class in (dict(attrs).get("class") or "").split():
                self._depth = 1
        if tag in _SKIP_TAGS:
            self._skip += 1
        elif tag in _BLOCK_TAGS and self._capturing and not self._skip:
            self.parts.append("\n- " if tag == "li" else "\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in _VOID_TAGS:
            return
        if tag in _SKIP_TAGS:
            self._skip = max(0, self._skip - 1)
        elif tag in _BLOCK_TAGS and self._capturing and not self._skip:
            self.parts.append("\n")
        if self.container_class is not None and self._depth > 0:
            self._depth -= 1
            if self._depth == 0:
                self._done = True

    def handle_data(self, data: str) -> None:
        if self._capturing and not self._skip:
            self.parts.append(data)


_SPACES = re.compile("[ \\t\\r\\f\\v\\u00a0\\u200b]+")
_BLANK_LINES = re.compile(r"\n\s*\n+")


def html_to_text(markup: str, *, container_class: str | None = None, limit: int) -> str:
    """Visible text of an HTML fragment or page, whitespace-normalised and truncated."""
    parser = _TextExtractor(container_class)
    parser.feed(markup or "")
    parser.close()
    text = html.unescape("".join(parser.parts))
    text = _SPACES.sub(" ", text)
    text = "\n".join(line.strip() for line in text.split("\n"))
    text = _BLANK_LINES.sub("\n", text).strip()
    text = re.sub(r"\n- *\n", "\n- ", text)
    return truncate(text, limit)


def truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = text[:limit]
    # Prefer to stop at the end of a sentence or line.
    stop = max(cut.rfind(". "), cut.rfind("\n"))
    if stop > limit * 0.6:
        cut = cut[: stop + 1]
    elif not text[limit].isspace() and (space := cut.rfind(" ")) > limit * 0.6:
        cut = cut[:space]  # otherwise, at least not in the middle of a word
    return cut.rstrip() + " …"


# ------------------------------------------------------------------- normalise


def _money(value: Any) -> float | None:
    try:
        amount = float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return None
    return round(amount, 2) if 0 <= amount < 10_000_000 else None


def _clean(value: Any, limit: int = 200) -> str:
    return _SPACES.sub(" ", str(value or "")).strip()[:limit]


_READABLE_TAG = re.compile(r"[A-Za-z0-9][A-Za-z0-9 &'\-/+.%]{1,31}")


def normalize_product(raw: dict[str, Any], host: str) -> dict[str, Any] | None:
    """One ``products.json`` entry as the record the rest of the app uses.

    Returns ``None`` for entries that cannot be sold or shown (no handle, no
    title, nothing with a price).
    """
    handle, title = _clean(raw.get("handle"), 255), _clean(raw.get("title"), 255)
    if not handle or not title or not re.fullmatch(r"[\w\-%.]+", handle):
        return None

    variants = []
    for v in (raw.get("variants") or [])[:MAX_VARIANTS]:
        price = _money(v.get("price"))
        if price is None or v.get("id") is None:
            continue
        compare = _money(v.get("compare_at_price"))
        variants.append(
            {
                "id": str(v["id"]),
                "title": _clean(v.get("title")) or "Default",
                "price": price,
                "compare_at": compare if compare and compare > price else None,
                "available": bool(v.get("available")),
                "sku": _clean(v.get("sku"), 64),
            }
        )
    # No priced variant, or a zero-price placeholder some themes keep as "products".
    if not variants or max(v["price"] for v in variants) <= 0:
        return None

    options = []
    for opt in (raw.get("options") or [])[:3]:
        values = [_clean(x, 80) for x in (opt.get("values") or [])[:40]]
        name = _clean(opt.get("name"), 60)
        # Shopify gives option-less products a placeholder option; it carries no information.
        if name and values and not (name == "Title" and values == ["Default Title"]):
            options.append({"name": name, "values": values})
    if not options and len(variants) == 1:
        variants[0]["title"] = "Default"

    tags = raw.get("tags") or []
    if isinstance(tags, str):
        tags = tags.split(",")
    # Tags are mostly merchandising plumbing ("theme::key => value"); keep the readable ones.
    tags = [t for t in (_clean(t, 60) for t in tags[:60]) if _READABLE_TAG.fullmatch(t)]
    images = raw.get("images") or []
    image = images[0].get("src") if images and isinstance(images[0], dict) else None
    prices = [v["price"] for v in variants]
    compares = [v["compare_at"] for v in variants if v["compare_at"]]
    return {
        "id": str(raw.get("id") or handle),
        "handle": handle,
        "title": title,
        "vendor": _clean(raw.get("vendor"), 120),
        "type": _clean(raw.get("product_type"), 120),
        "tags": tags[:MAX_TAGS],
        "description": html_to_text(raw.get("body_html") or "", limit=MAX_DESCRIPTION),
        "price_min": min(prices),
        "price_max": max(prices),
        "compare_at": max(compares) if compares else None,
        "available": any(v["available"] for v in variants),
        "options": options,
        "variants": variants,
        "variant_count": len(raw.get("variants") or []),
        "image": image if isinstance(image, str) and image.startswith("https://") else None,
        "url": f"https://{host}/products/{handle}",
    }


@dataclass
class StoreData:
    slug: str
    host: str
    name: str
    currency: str = "USD"
    description: str = ""
    country: str = ""
    product_total: int | None = None  # how many the store says it has published
    products: list[dict[str, Any]] = field(default_factory=list)
    policies: dict[str, dict[str, str]] = field(default_factory=dict)  # topic -> {text, url}
    notes: list[str] = field(default_factory=list)  # what could not be read, for the UI
    demo: bool = False

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def from_json(cls, text: str) -> StoreData:
        return cls(**json.loads(text))


def slug_for(host: str) -> str:
    return host.removeprefix("www.")


def _name_from_host(host: str) -> str:
    return slug_for(host).split(".")[0].replace("-", " ").title()


# ---------------------------------------------------------------------- ingest


async def read_store(
    fetcher: Fetcher, *, max_products: int
) -> AsyncIterator[tuple[str, dict[str, Any]]]:
    """Read one store, yielding ``(event, data)`` progress pairs.

    The last pair is ``("store", {"store": StoreData})``. Raises ``FetchError``
    when the catalog itself cannot be read; a missing policy page is only noted.
    """
    slug = slug_for(fetcher.host)
    yield "stage", {"stage": "connect", "host": fetcher.host}

    # ---- catalog (page 1 also tells us whether this is a Shopify store at all)
    products: list[dict[str, Any]] = []
    seen: set[str] = set()
    page_no = 0
    while len(products) < max_products:
        page_no += 1
        path = f"/products.json?limit={PAGE_SIZE}&page={page_no}"
        try:
            page = await fetcher.get(path, max_bytes=12_000_000, accept="application/json")
            raw_products = json.loads(page.body).get("products")
            if not isinstance(raw_products, list):
                raise TypeError("no product list")
        except FetchError as exc:
            if page_no > 1:
                break  # keep what we have
            if exc.code == "not_found":
                raise FetchError(
                    "not_shopify",
                    "This does not look like a Shopify store, or its catalog is not public.",
                ) from exc
            raise
        except (ValueError, TypeError, AttributeError) as exc:
            if page_no > 1:
                break
            raise FetchError(
                "not_shopify",
                "This does not look like a Shopify store, or its catalog is not public.",
            ) from exc

        for raw in raw_products:
            product = normalize_product(raw, fetcher.host) if isinstance(raw, dict) else None
            if product and product["handle"] not in seen and len(products) < max_products:
                seen.add(product["handle"])
                products.append(product)
        if page_no == 1:
            yield "stage", {"stage": "catalog", "host": fetcher.host}
        yield "progress", {"stage": "catalog", "count": len(products)}
        if len(raw_products) < PAGE_SIZE:
            break

    if not products:
        raise FetchError("empty", "This store's public catalog is empty.")

    # The redirect on page 1 may have moved us to the store's real host name.
    host = fetcher.host
    for product in products:
        product["url"] = f"https://{host}/products/{product['handle']}"
    store = StoreData(slug=slug, host=host, name=_name_from_host(host), products=products)

    # ---- name and currency
    yield "stage", {"stage": "details"}
    try:
        page = await fetcher.get("/meta.json", max_bytes=200_000, accept="application/json")
        meta = json.loads(page.body)
        store.name = _clean(meta.get("name"), 80) or store.name
        currency = _clean(meta.get("currency"), 3).upper()
        store.currency = currency if re.fullmatch(r"[A-Z]{3}", currency) else "USD"
        store.description = truncate(_clean(meta.get("description"), 600), 280)
        store.country = _clean(meta.get("country"), 2).upper()
        total = meta.get("published_products_count")
        store.product_total = total if isinstance(total, int) and total >= len(products) else None
    except (FetchError, ValueError, AttributeError):
        store.notes.append("meta")

    # ---- policies
    yield "stage", {"stage": "policies"}
    for topic, path in POLICY_PATHS.items():
        try:
            page = await fetcher.get(path, max_bytes=4_000_000, accept="text/html")
            text = html_to_text(page.text, container_class="shopify-policy__body", limit=MAX_POLICY)
            if len(text) < 80:  # themes that do not use the standard policy container
                text = html_to_text(page.text, container_class="rte", limit=MAX_POLICY)
            if len(text) >= 80:
                store.policies[topic] = {"text": text, "url": f"https://{host}{path}"}
            else:
                store.notes.append(f"policy:{topic}")
        except FetchError as exc:
            store.notes.append(f"policy:{topic}:{exc.code}")
        yield "progress", {"stage": "policies", "found": sorted(store.policies)}

    yield "store", {"store": store}
