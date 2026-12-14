"""Persistence and the in-memory registry of built stores.

SQLite holds three things: the stores that have been read (catalog JSON,
compressed, plus the embedding matrix), a log of build attempts (for the
per-visitor and per-day limits), and a log of turns (for the numbers the site
shows about itself). ``Stores`` keeps the most recently used catalogs indexed
in memory.
"""

from __future__ import annotations

import io
import json
import zlib
from collections import OrderedDict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import aiosqlite
import numpy as np

from .catalog import Embedder, StoreIndex
from .shopify import StoreData

SCHEMA = """
CREATE TABLE IF NOT EXISTS stores (
    slug TEXT PRIMARY KEY,
    host TEXT NOT NULL,
    name TEXT NOT NULL,
    currency TEXT NOT NULL,
    product_count INTEGER NOT NULL,
    built_at TEXT NOT NULL,
    last_used TEXT NOT NULL,
    demo INTEGER NOT NULL DEFAULT 0,
    data BLOB NOT NULL,
    embeddings BLOB,
    starters TEXT NOT NULL DEFAULT '{}',
    report TEXT
);
CREATE TABLE IF NOT EXISTS builds (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    visitor TEXT NOT NULL,
    slug TEXT NOT NULL,
    outcome TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS builds_by_time ON builds (created_at);
CREATE TABLE IF NOT EXISTS turns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    conversation_id TEXT NOT NULL,
    turn_index INTEGER NOT NULL,
    visitor TEXT NOT NULL,
    store TEXT NOT NULL,
    lang TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'chat',
    user_message TEXT NOT NULL,
    reply TEXT NOT NULL,
    status TEXT NOT NULL,
    claims INTEGER NOT NULL,
    caught INTEGER NOT NULL,
    tool_calls INTEGER NOT NULL,
    latency_ms INTEGER NOT NULL,
    tokens_in INTEGER NOT NULL,
    tokens_out INTEGER NOT NULL,
    cost_usd REAL NOT NULL,
    agent_model TEXT NOT NULL,
    checker_model TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    checker_version TEXT NOT NULL,
    receipt TEXT NOT NULL,
    spans TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS turns_by_conversation ON turns (conversation_id, turn_index);
CREATE INDEX IF NOT EXISTS turns_by_time ON turns (created_at);
CREATE TABLE IF NOT EXISTS spend (
    day TEXT PRIMARY KEY,
    cost_usd REAL NOT NULL
);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _pack_matrix(matrix: np.ndarray | None) -> bytes | None:
    if matrix is None:
        return None
    buffer = io.BytesIO()
    # Half precision is plenty for cosine ranking and halves the row size.
    np.save(buffer, matrix.astype(np.float16), allow_pickle=False)
    return buffer.getvalue()


def _unpack_matrix(blob: bytes | None) -> np.ndarray | None:
    if not blob:
        return None
    return np.load(io.BytesIO(blob), allow_pickle=False).astype(np.float32)


class Database:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._db: aiosqlite.Connection | None = None

    async def open(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._db = await aiosqlite.connect(self.path)
        self._db.row_factory = aiosqlite.Row
        await self._db.execute("PRAGMA journal_mode=WAL")
        await self._db.executescript(SCHEMA)
        await self._db.commit()

    async def close(self) -> None:
        if self._db is not None:
            await self._db.close()

    @property
    def db(self) -> aiosqlite.Connection:
        assert self._db is not None, "database is not open"
        return self._db

    # ------------------------------------------------------------- stores

    async def save_store(
        self,
        store: StoreData,
        matrix: np.ndarray | None,
        starters: dict[str, list[str]],
        *,
        keep: int,
    ) -> str:
        built_at = _now()
        await self.db.execute(
            """INSERT INTO stores (slug, host, name, currency, product_count, built_at, last_used,
                                   demo, data, embeddings, starters, report)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
               ON CONFLICT(slug) DO UPDATE SET host=excluded.host, name=excluded.name,
                   currency=excluded.currency, product_count=excluded.product_count,
                   built_at=excluded.built_at, last_used=excluded.last_used, demo=excluded.demo,
                   data=excluded.data, embeddings=excluded.embeddings, starters=excluded.starters,
                   report=NULL""",
            (
                store.slug,
                store.host,
                store.name,
                store.currency,
                len(store.products),
                built_at,
                built_at,
                int(store.demo),
                zlib.compress(store.to_json().encode(), 6),
                _pack_matrix(matrix),
                json.dumps(starters, ensure_ascii=False),
            ),
        )
        # Bound the disk: the least recently used real stores go first.
        await self.db.execute(
            """DELETE FROM stores WHERE demo = 0 AND slug NOT IN
               (SELECT slug FROM stores WHERE demo = 0 ORDER BY last_used DESC LIMIT ?)""",
            (keep,),
        )
        await self.db.commit()
        return built_at

    async def load_store(self, slug: str) -> dict[str, Any] | None:
        cursor = await self.db.execute("SELECT * FROM stores WHERE slug = ?", (slug,))
        row = await cursor.fetchone()
        if row is None:
            return None
        return {
            "store": StoreData.from_json(zlib.decompress(row["data"]).decode()),
            "matrix": _unpack_matrix(row["embeddings"]),
            "starters": json.loads(row["starters"]),
            "built_at": row["built_at"],
            "report": json.loads(row["report"]) if row["report"] else None,
        }

    async def store_built_at(self, slug: str) -> str | None:
        cursor = await self.db.execute("SELECT built_at FROM stores WHERE slug = ?", (slug,))
        row = await cursor.fetchone()
        return row["built_at"] if row else None

    async def touch_store(self, slug: str) -> None:
        await self.db.execute("UPDATE stores SET last_used = ? WHERE slug = ?", (_now(), slug))
        await self.db.commit()

    async def save_report(self, slug: str, report: dict[str, Any]) -> None:
        await self.db.execute(
            "UPDATE stores SET report = ? WHERE slug = ?",
            (json.dumps(report, ensure_ascii=False), slug),
        )
        await self.db.commit()

    async def recent_stores(self, limit: int) -> list[dict[str, Any]]:
        cursor = await self.db.execute(
            """SELECT slug, host, name, currency, product_count, built_at, demo,
                      report IS NOT NULL AS has_report
               FROM stores ORDER BY demo DESC, last_used DESC LIMIT ?""",
            (limit,),
        )
        return [dict(row) for row in await cursor.fetchall()]

    # ------------------------------------------------------------- builds

    async def log_build(self, visitor: str, slug: str, outcome: str) -> None:
        await self.db.execute(
            "INSERT INTO builds (created_at, visitor, slug, outcome) VALUES (?, ?, ?, ?)",
            (_now(), visitor, slug, outcome),
        )
        await self.db.commit()

    async def builds_last_day(self, visitor: str | None = None) -> int:
        since = (datetime.now(UTC) - timedelta(days=1)).isoformat(timespec="seconds")
        if visitor is None:
            cursor = await self.db.execute(
                "SELECT COUNT(*) FROM builds WHERE created_at >= ?", (since,)
            )
        else:
            cursor = await self.db.execute(
                "SELECT COUNT(*) FROM builds WHERE created_at >= ? AND visitor = ?",
                (since, visitor),
            )
        return (await cursor.fetchone())[0]

    # -------------------------------------------------------------- turns

    async def conversation(self, conversation_id: str) -> dict[str, Any] | None:
        cursor = await self.db.execute(
            """SELECT visitor, store, COUNT(*) AS turns FROM turns
               WHERE conversation_id = ? GROUP BY conversation_id""",
            (conversation_id,),
        )
        row = await cursor.fetchone()
        return dict(row) if row else None

    async def save_turn(self, turn: dict[str, Any]) -> None:
        columns = [
            "conversation_id",
            "turn_index",
            "visitor",
            "store",
            "lang",
            "source",
            "user_message",
            "reply",
            "status",
            "claims",
            "caught",
            "tool_calls",
            "latency_ms",
            "tokens_in",
            "tokens_out",
            "cost_usd",
            "agent_model",
            "checker_model",
            "prompt_version",
            "checker_version",
        ]
        await self.db.execute(
            f"""INSERT INTO turns (created_at, {", ".join(columns)}, receipt, spans)
                VALUES (?, {", ".join("?" for _ in columns)}, ?, ?)""",
            (
                _now(),
                *[turn[c] for c in columns],
                json.dumps(turn["receipt"], ensure_ascii=False),
                json.dumps(turn["spans"]),
            ),
        )
        await self.db.commit()

    async def forget_old_conversations(self, days: int) -> list[str]:
        """Forgets what was said in conversations that ended more than `days` ago.

        The text, the receipt and the visitor hash are erased; the row and its
        counts stay, so the totals the site shows about itself do not shrink.
        Returns the ids forgotten, so their graph checkpoints can go too.
        """
        cutoff = (datetime.now(UTC) - timedelta(days=days)).isoformat(timespec="seconds")
        cursor = await self.db.execute(
            """SELECT conversation_id FROM turns GROUP BY conversation_id
               HAVING MAX(created_at) < ? AND MAX(visitor) != ''""",
            (cutoff,),
        )
        ids = [row[0] for row in await cursor.fetchall()]
        for conversation_id in ids:
            await self.db.execute(
                """UPDATE turns SET user_message = '', reply = '', visitor = '',
                                    receipt = '{}', spans = '[]'
                   WHERE conversation_id = ?""",
                (conversation_id,),
            )
        await self.db.execute("DELETE FROM builds WHERE created_at < ?", (cutoff,))
        await self.db.commit()
        return ids

    async def add_spend(self, cost_usd: float) -> None:
        day = datetime.now(UTC).date().isoformat()
        await self.db.execute(
            """INSERT INTO spend (day, cost_usd) VALUES (?, ?)
               ON CONFLICT(day) DO UPDATE SET cost_usd = cost_usd + excluded.cost_usd""",
            (day, cost_usd),
        )
        await self.db.commit()

    async def spend_today(self) -> float:
        cursor = await self.db.execute(
            "SELECT cost_usd FROM spend WHERE day = ?", (datetime.now(UTC).date().isoformat(),)
        )
        row = await cursor.fetchone()
        return float(row[0]) if row else 0.0

    async def totals(self) -> dict[str, Any]:
        """The numbers the site shows about itself. Chat turns only, never eval runs."""
        cursor = await self.db.execute(
            """SELECT COUNT(*) AS answers,
                      COALESCE(SUM(claims), 0) AS claims,
                      COALESCE(SUM(caught), 0) AS caught,
                      COALESCE(SUM(status = 'withheld'), 0) AS withheld,
                      COUNT(DISTINCT conversation_id) AS conversations
               FROM turns WHERE source = 'chat'"""
        )
        totals = dict(await cursor.fetchone())
        cursor = await self.db.execute("SELECT COUNT(*) FROM stores WHERE demo = 0")
        totals["stores"] = (await cursor.fetchone())[0]
        return totals


class Stores:
    """Built stores, with the most recently used ones indexed in memory."""

    def __init__(self, database: Database, embedder: Embedder, *, cache_size: int = 16) -> None:
        self.database = database
        self.embedder = embedder
        self.cache_size = cache_size
        self._cache: OrderedDict[str, dict[str, Any]] = OrderedDict()

    def _remember(self, slug: str, entry: dict[str, Any]) -> None:
        self._cache[slug] = entry
        self._cache.move_to_end(slug)
        while len(self._cache) > self.cache_size:
            # The demo store is always kept: it must work with no network at all.
            victim = next(s for s, e in self._cache.items() if not e["index"].store.demo)
            del self._cache[victim]

    async def get(self, slug: str) -> dict[str, Any] | None:
        """``{"index", "starters", "built_at", "report"}`` for a built store, or ``None``."""
        if slug in self._cache:
            self._cache.move_to_end(slug)
            return self._cache[slug]
        row = await self.database.load_store(slug)
        if row is None:
            return None
        entry = {
            "index": StoreIndex(row["store"], self.embedder, row["matrix"]),
            "starters": row["starters"],
            "built_at": row["built_at"],
            "report": row["report"],
        }
        self._remember(slug, entry)
        return entry

    def index(self, slug: str) -> StoreIndex:
        """The loaded index of a store. Call ``get`` first; this is the graph's sync lookup."""
        return self._cache[slug]["index"]

    async def put(
        self,
        store: StoreData,
        matrix: np.ndarray | None,
        starters: dict[str, list[str]],
        *,
        keep: int,
    ) -> dict[str, Any]:
        built_at = await self.database.save_store(store, matrix, starters, keep=keep)
        entry = {
            "index": StoreIndex(store, self.embedder, matrix),
            "starters": starters,
            "built_at": built_at,
            "report": None,
        }
        self._remember(store.slug, entry)
        return entry

    async def set_report(self, slug: str, report: dict[str, Any]) -> None:
        await self.database.save_report(slug, report)
        if slug in self._cache:
            self._cache[slug]["report"] = report

    def is_fresh(self, built_at: str, ttl_hours: int) -> bool:
        age = datetime.now(UTC) - datetime.fromisoformat(built_at)
        return age < timedelta(hours=ttl_hours)
