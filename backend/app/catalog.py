"""One store's catalog, indexed for search: the assistant's only source of truth.

``StoreIndex`` wraps a ``StoreData`` record with the lookups the tools need and
a hybrid retriever: BM25 keywords plus dense embeddings, fused with reciprocal
rank fusion. Catalogs here are a few hundred products, so the vector index is a
NumPy matrix and search is brute-force cosine similarity; swapping in pgvector
or FAISS would change nothing above this module.

Embeddings are optional. Without ``fastembed`` (or with
``VOUCH_EMBEDDINGS=off``) search degrades to BM25 only.
"""

from __future__ import annotations

import logging
import re
import threading
from collections import Counter
from collections.abc import Callable
from typing import Any

import numpy as np
from rank_bm25 import BM25Okapi

from .config import Settings
from .shopify import StoreData

log = logging.getLogger(__name__)

_TOKEN = re.compile(r"[a-z0-9]+")
_STOP = frozenset(
    [
        "a",
        "about",
        "an",
        "and",
        "any",
        "are",
        "as",
        "at",
        "be",
        "but",
        "by",
        "can",
        "do",
        "does",
        "for",
        "from",
        "has",
        "have",
        "how",
        "i",
        "in",
        "is",
        "it",
        "its",
        "me",
        "my",
        "need",
        "of",
        "on",
        "or",
        "please",
        "some",
        "something",
        "tell",
        "that",
        "the",
        "their",
        "there",
        "this",
        "to",
        "want",
        "was",
        "what",
        "which",
        "with",
        "would",
        "you",
        "your",
        "looking",
        "show",
        "give",
        "get",
        "got",
        "find",
        "im",
    ]
)
RRF_K = 60
# Cosine similarity below which a product that shares no keyword with the query
# is not offered as a match. Nearest-neighbour search always returns something;
# this is what lets an off-catalog request come back empty.
DENSE_FLOOR = 0.62
EMBED_BATCH = 32


def tokenize(text: str) -> list[str]:
    tokens = []
    for tok in _TOKEN.findall(text.lower()):
        if tok in _STOP:
            continue
        # A deliberately light stemmer: enough to match "runners" with "runner".
        if len(tok) > 3 and tok.endswith("ies"):
            tok = tok[:-3] + "y"
        elif len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss"):
            tok = tok[:-1]
        tokens.append(tok)
    return tokens


def product_document(p: dict[str, Any], description_chars: int = 600) -> str:
    """The text a product is indexed under."""
    options = "; ".join(f"{o['name']}: {', '.join(o['values'][:12])}" for o in p["options"])
    parts = [
        p["title"],
        p["type"],
        p["vendor"],
        ", ".join(p["tags"]),
        options,
        p["description"][:description_chars],
    ]
    return ". ".join(part for part in parts if part)


# ------------------------------------------------------------------- embeddings


class Embedder:
    """The local embedding model, loaded once and shared by every store."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._model: Any = None
        self._failed = settings.embeddings == "off"
        self._lock = threading.Lock()

    @property
    def available(self) -> bool:
        return self._load() is not None

    def _load(self) -> Any:
        if self._model is None and not self._failed:
            with self._lock:
                if self._model is None and not self._failed:
                    try:
                        from fastembed import TextEmbedding

                        self._model = TextEmbedding(model_name=self.settings.embedding_model)
                    except Exception as exc:  # missing package, no network for the download...
                        if self.settings.embeddings == "on":
                            raise
                        log.info("Embeddings unavailable (%s); search is BM25 only.", exc)
                        self._failed = True
        return self._model

    def embed(
        self, texts: list[str], progress: Callable[[int], None] | None = None
    ) -> np.ndarray | None:
        """Unit-length vectors for ``texts`` (blocking: call from a worker thread)."""
        model = self._load()
        if model is None:
            return None
        rows: list[np.ndarray] = []
        for start in range(0, len(texts), EMBED_BATCH):
            batch = texts[start : start + EMBED_BATCH]
            rows.extend(np.asarray(v, dtype=np.float32) for v in model.embed(batch))
            if progress:
                progress(min(len(texts), start + EMBED_BATCH))
        matrix = np.vstack(rows)
        return matrix / np.linalg.norm(matrix, axis=1, keepdims=True)


# ------------------------------------------------------------------------ index


class StoreIndex:
    def __init__(
        self, store: StoreData, embedder: Embedder | None = None, matrix: np.ndarray | None = None
    ) -> None:
        self.store = store
        self.products = store.products
        self.by_handle = {p["handle"]: p for p in self.products}
        self.by_variant = {v["id"]: (p, v) for p in self.products for v in p["variants"]}
        documents = [tokenize(product_document(p)) or ["-"] for p in self.products]
        self.bm25 = BM25Okapi(documents)
        self._terms = [set(document) for document in documents]
        self._embedder = embedder
        self.matrix = matrix if matrix is not None and len(matrix) == len(self.products) else None

    @property
    def mode(self) -> str:
        return "hybrid" if self.matrix is not None else "bm25"

    def documents(self) -> list[str]:
        """The texts to embed: shorter than the keyword documents, so a build stays quick."""
        return [product_document(p, description_chars=240) for p in self.products]

    def get(self, handle: str) -> dict[str, Any] | None:
        return self.by_handle.get(str(handle).strip().strip("/").split("/")[-1].lower())

    def types(self, limit: int = 8) -> list[tuple[str, int]]:
        return Counter(p["type"] for p in self.products if p["type"]).most_common(limit)

    def search(
        self,
        query: str,
        *,
        max_price: float | None = None,
        in_stock_only: bool = False,
        k: int = 6,
    ) -> list[dict[str, Any]]:
        allowed = [
            i
            for i, p in enumerate(self.products)
            if (max_price is None or p["price_min"] <= max_price)
            and (not in_stock_only or p["available"])
        ]
        if not allowed:
            return []
        terms = tokenize(query)
        sparse = self.bm25.get_scores(terms)
        # Whether a product shares a word with the query is asked directly. A BM25
        # score cannot say: in a catalog of a few products, a word that half of
        # them contain has an inverse document frequency of exactly zero.
        shared = [len(self._terms[i].intersection(terms)) for i in range(len(self.products))]
        rankings = [sorted(allowed, key=lambda i: (-sparse[i], -shared[i]))]
        dense = None
        if self.matrix is not None and self._embedder is not None:
            vector = self._embedder.embed([query])
            if vector is not None:
                dense = self.matrix @ vector[0]
                rankings.append(sorted(allowed, key=lambda i: -dense[i]))

        # Reciprocal rank fusion: robust to the two scorers living on different scales.
        fused: dict[int, float] = {}
        for ranking in rankings:
            for rank, idx in enumerate(ranking):
                fused[idx] = fused.get(idx, 0.0) + 1.0 / (RRF_K + rank + 1)
        ordered = sorted(allowed, key=lambda i: -fused[i])
        if dense is not None:
            ordered = [i for i in ordered if shared[i] or dense[i] >= DENSE_FLOOR]
        else:
            ordered = [i for i in ordered if shared[i]]
        return [self.products[i] for i in ordered[:k]]


# ------------------------------------------------------------------------ money

_SYMBOLS = {"USD": "$", "CAD": "$", "AUD": "$", "NZD": "$", "SGD": "$", "GBP": "£", "EUR": "€"}


def money(amount: float, currency: str) -> str:
    """An amount the way a shopper reads it: "$449", "$36.50", "1,200 JPY"."""
    text = f"{amount:,.2f}".removesuffix(".00")
    symbol = _SYMBOLS.get(currency)
    return f"{symbol}{text}" if symbol else f"{text} {currency}"


# ------------------------------------------------------------------------- cart


def empty_cart() -> dict[str, Any]:
    return {"items": []}


def cart_summary(cart: dict[str, Any], store: StoreData) -> dict[str, Any]:
    """The cart with its totals and, for a real store, a link that opens the same
    cart on the store's own checkout. Nothing is ordered here."""
    items = cart["items"]
    subtotal = round(sum(i["unit_price"] * i["quantity"] for i in items), 2)
    checkout_url = None
    if items and not store.demo:
        lines = ",".join(f"{i['variant_id']}:{i['quantity']}" for i in items)
        checkout_url = f"https://{store.host}/cart/{lines}"
    return {
        "items": items,
        "item_count": sum(i["quantity"] for i in items),
        "subtotal": subtotal,
        "currency": store.currency,
        "checkout_url": checkout_url,
    }
