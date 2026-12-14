"""Tools the assistant can call, with Pydantic-validated arguments.

Every tool reads from one store's ``StoreIndex`` and returns JSON. The tool
runtime also keeps the list of what the assistant has looked at (``seen``,
``policies_read``): that list is the evidence the checker later compares the
draft reply to, so a product the assistant never looked up cannot be vouched for.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from .catalog import StoreIndex, cart_summary, money

SEARCH_RESULTS = 6
DETAIL_VARIANTS = 40
OPTION_VALUES = 14
MAX_QUANTITY = 10
MAX_CART_LINES = 12

PolicyTopic = Literal["returns", "shipping"]


class SearchProductsArgs(BaseModel):
    query: str = Field(
        max_length=200, description="What the customer is looking for, in natural language."
    )
    max_price: float | None = Field(
        default=None, ge=0, description="Upper price limit, in the store's currency."
    )
    in_stock_only: bool = Field(
        default=False,
        description="Leave out sold-out products. Keep false when looking a product up by "
        "name, so that a sold-out product is found and reported as such.",
    )


class ProductDetailsArgs(BaseModel):
    handle: str = Field(max_length=255, description="The product's handle from a search result.")
    variant_search: str | None = Field(
        default=None,
        max_length=80,
        description="Optional words to narrow the variant list, such as 'Queen White' or "
        "'10.5'. Useful when a product has many variants.",
    )


class StorePolicyArgs(BaseModel):
    topic: PolicyTopic = Field(description="Which published policy to read.")


class AddToCartArgs(BaseModel):
    variant_id: str = Field(
        max_length=32, description="A variant id from get_product_details, for the exact option."
    )
    quantity: int = Field(default=1, ge=1, le=MAX_QUANTITY, description="How many to add (1-10).")


class RemoveFromCartArgs(BaseModel):
    variant_id: str = Field(max_length=32, description="The variant id of the cart line to remove.")


class ViewCartArgs(BaseModel):
    pass


@dataclass
class ToolOutcome:
    content: str
    summary: str
    is_error: bool = False


def _schema(model: type[BaseModel]) -> dict[str, Any]:
    """JSON Schema for the API, without Pydantic's cosmetic ``title`` keys."""

    def strip(node: Any) -> Any:
        if isinstance(node, dict):
            return {k: strip(v) for k, v in node.items() if k != "title"}
        if isinstance(node, list):
            return [strip(v) for v in node]
        return node

    schema = strip(model.model_json_schema())
    schema.setdefault("properties", {})
    schema["additionalProperties"] = False
    return schema


_TOOLS: list[tuple[str, str, type[BaseModel]]] = [
    (
        "search_products",
        (
            "Search this store's catalog. Returns up to 6 products with handle, title, type, price "
            "range, whether anything is available, and option names. Call this before recommending "
            "or describing any product. Results are the closest matches, so check that they are "
            "what the customer asked for. An empty result means the catalog has nothing like it."
        ),
        SearchProductsArgs,
    ),
    (
        "get_product_details",
        (
            "Read one product in full: description, options, and its variants with id, price and "
            "availability. Call this before stating sizes, colours, materials or availability, and "
            "before adding to the cart."
        ),
        ProductDetailsArgs,
    ),
    (
        "get_store_policy",
        (
            "Read the store's published returns or shipping policy. Call this before stating "
            "anything about returns, refunds, exchanges, shipping costs or delivery times."
        ),
        StorePolicyArgs,
    ),
    (
        "add_to_cart",
        "Add one variant of a product to the customer's cart. Sold-out variants are refused.",
        AddToCartArgs,
    ),
    ("remove_from_cart", "Remove a line from the customer's cart.", RemoveFromCartArgs),
    ("view_cart", "Show the customer's cart with its subtotal.", ViewCartArgs),
]
_ARGS = {name: model for name, _, model in _TOOLS}


def tool_schemas() -> list[dict[str, Any]]:
    return [
        {"name": name, "description": description, "input_schema": _schema(model)}
        for name, description, model in _TOOLS
    ]


# ------------------------------------------------------------------ product views


def brief(p: dict[str, Any], currency: str) -> dict[str, Any]:
    """The compact product view returned by search. Prices are written out
    ("$449") so the assistant repeats them exactly as a shopper expects to read them."""
    view: dict[str, Any] = {
        "handle": p["handle"],
        "title": p["title"],
        "type": p["type"],
        "vendor": p["vendor"],
        "price": money(p["price_min"], currency),
    }
    if p["price_max"] != p["price_min"]:
        view["price_up_to"] = money(p["price_max"], currency)
    if p["compare_at"]:
        view["compare_at"] = money(p["compare_at"], currency)
    view["available"] = p["available"]
    if p["options"]:
        view["options"] = {
            o["name"]: o["values"][:OPTION_VALUES]
            + (
                [f"+{len(o['values']) - OPTION_VALUES} more"]
                if len(o["values"]) > OPTION_VALUES
                else []
            )
            for o in p["options"]
        }
    return view


def detail(p: dict[str, Any], currency: str, variant_search: str | None = None) -> dict[str, Any]:
    """The full product view returned by get_product_details."""
    variants = p["variants"]
    if variant_search:
        words = variant_search.lower().split()
        narrowed = [v for v in variants if all(w in v["title"].lower() for w in words)]
        variants = narrowed or variants
    shown = variants[:DETAIL_VARIANTS]
    view = brief(p, currency)
    view.update(
        {
            "description": p["description"] or "(the store gives no description)",
            "tags": p["tags"],
            "variants": [
                {
                    "variant_id": v["id"],
                    "title": v["title"],
                    "price": money(v["price"], currency),
                    **({"compare_at": money(v["compare_at"], currency)} if v["compare_at"] else {}),
                    "available": v["available"],
                }
                for v in shown
            ],
        }
    )
    hidden = p["variant_count"] - len(shown)
    if hidden > 0:
        view["variants_not_shown"] = hidden
        view["note"] = "Use variant_search to find a specific size or colour."
    return view


# ------------------------------------------------------------------------ runtime


class ToolRuntime:
    """Executes tool calls for one turn against one store and one cart."""

    def __init__(
        self,
        index: StoreIndex,
        cart: dict[str, Any],
        seen: dict[str, str],
        policies_read: list[str],
    ) -> None:
        self.index = index
        self.cart = {"items": [dict(i) for i in cart["items"]]}
        self.seen = dict(seen)  # handle -> "brief" | "full"
        self.policies_read = list(policies_read)

    def run(self, name: str, raw_input: dict[str, Any]) -> ToolOutcome:
        model = _ARGS.get(name)
        if model is None:
            return ToolOutcome(_err(f"Unknown tool '{name}'."), "unknown tool", True)
        try:
            args = model.model_validate(raw_input or {})
        except ValidationError as exc:
            problems = "; ".join(
                f"{'.'.join(str(p) for p in e['loc']) or 'input'}: {e['msg']}" for e in exc.errors()
            )
            return ToolOutcome(_err(f"Invalid arguments: {problems}"), "invalid arguments", True)
        return getattr(self, f"_{name}")(args)

    # --------------------------------------------------------------- tools

    def _search_products(self, a: SearchProductsArgs) -> ToolOutcome:
        results = self.index.search(
            a.query, max_price=a.max_price, in_stock_only=a.in_stock_only, k=SEARCH_RESULTS
        )
        for product in results:
            self.seen.setdefault(product["handle"], "brief")
        currency = self.index.store.currency
        payload: dict[str, Any] = {
            "currency": currency,
            "results": [brief(p, currency) for p in results],
        }
        if not results:
            payload["note"] = "Nothing in this store's catalog matches."
        count = len(results)
        return ToolOutcome(json.dumps(payload), f"{count} result{'s' if count != 1 else ''}")

    def _get_product_details(self, a: ProductDetailsArgs) -> ToolOutcome:
        product = self.index.get(a.handle)
        if product is None:
            return ToolOutcome(
                _err(f"No product with handle '{a.handle}' exists in this store's catalog."),
                "not found",
                True,
            )
        self.seen[product["handle"]] = "full"
        currency = self.index.store.currency
        payload = {"currency": currency, "product": detail(product, currency, a.variant_search)}
        return ToolOutcome(json.dumps(payload), product["title"])

    def _get_store_policy(self, a: StorePolicyArgs) -> ToolOutcome:
        policy = self.index.store.policies.get(a.topic)
        if policy is None:
            return ToolOutcome(
                _err(
                    f"The store's {a.topic} policy could not be read. Tell the customer you "
                    "don't have it and that it is on the store's website."
                ),
                "not available",
                True,
            )
        if a.topic not in self.policies_read:
            self.policies_read.append(a.topic)
        return ToolOutcome(json.dumps({"topic": a.topic, "policy": policy["text"]}), a.topic)

    def _add_to_cart(self, a: AddToCartArgs) -> ToolOutcome:
        found = self.index.by_variant.get(a.variant_id.strip())
        if found is None:
            return ToolOutcome(
                _err(
                    f"No variant with id '{a.variant_id}' exists. Use a variant_id from "
                    "get_product_details."
                ),
                "not found",
                True,
            )
        product, variant = found
        name = product["title"] + (
            "" if variant["title"] == "Default" else f" ({variant['title']})"
        )
        if not variant["available"]:
            return ToolOutcome(_err(f"{name} is sold out and cannot be added."), "sold out", True)
        self.seen[product["handle"]] = "full"
        for item in self.cart["items"]:
            if item["variant_id"] == variant["id"]:
                item["quantity"] = min(MAX_QUANTITY, item["quantity"] + a.quantity)
                break
        else:
            if len(self.cart["items"]) >= MAX_CART_LINES:
                return ToolOutcome(_err("The cart is full."), "cart full", True)
            self.cart["items"].append(
                {
                    "variant_id": variant["id"],
                    "handle": product["handle"],
                    "title": product["title"],
                    "variant_title": variant["title"],
                    "unit_price": variant["price"],
                    "quantity": a.quantity,
                    "image": product["image"],
                }
            )
        return self._cart_outcome()

    def _remove_from_cart(self, a: RemoveFromCartArgs) -> ToolOutcome:
        before = len(self.cart["items"])
        self.cart["items"] = [
            i for i in self.cart["items"] if i["variant_id"] != a.variant_id.strip()
        ]
        if len(self.cart["items"]) == before:
            return ToolOutcome(_err("That variant is not in the cart."), "not in cart", True)
        return self._cart_outcome()

    def _view_cart(self, a: ViewCartArgs) -> ToolOutcome:
        return self._cart_outcome()

    def _cart_outcome(self) -> ToolOutcome:
        summary = cart_for_model(cart_summary(self.cart, self.index.store))
        count = summary["item_count"]
        return ToolOutcome(
            json.dumps({"cart": summary}), f"{count} item{'s' if count != 1 else ''}"
        )


def cart_for_model(summary: dict[str, Any]) -> dict[str, Any]:
    """The cart as the assistant sees it: no image links, no checkout link to paste."""
    currency = summary["currency"]
    return {
        "items": [
            {
                "variant_id": i["variant_id"],
                "title": i["title"],
                "variant": i["variant_title"],
                "unit_price": money(i["unit_price"], currency),
                "quantity": i["quantity"],
                "line_total": money(round(i["unit_price"] * i["quantity"], 2), currency),
            }
            for i in summary["items"]
        ],
        "item_count": summary["item_count"],
        "subtotal": money(summary["subtotal"], currency),
        "currency": currency,
    }


def _err(message: str) -> str:
    return json.dumps({"error": message})
