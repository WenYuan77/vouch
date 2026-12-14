"""Old conversations are forgotten: the text goes, the counts stay."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.store import Database


def turn(conversation_id: str, index: int = 0) -> dict[str, Any]:
    return {
        "conversation_id": conversation_id,
        "turn_index": index,
        "visitor": "abc123",
        "store": "demo",
        "lang": "en",
        "source": "chat",
        "user_message": "Is the tent in stock? My email is someone@example.com",
        "reply": "The Ridgeline 2 Tent is in stock.",
        "status": "verified",
        "claims": 2,
        "caught": 1,
        "tool_calls": 1,
        "latency_ms": 900,
        "tokens_in": 100,
        "tokens_out": 20,
        "cost_usd": 0.0004,
        "agent_model": "m",
        "checker_model": "m",
        "prompt_version": "v",
        "checker_version": "v",
        "receipt": {"claims": [{"statement": "in stock"}]},
        "spans": [{"name": "agent"}],
    }


async def test_old_conversations_lose_their_text_but_keep_their_counts(tmp_path: Path) -> None:
    database = Database(tmp_path / "t.db")
    await database.open()
    try:
        await database.save_turn(turn("old", 0))
        await database.save_turn(turn("old", 1))
        await database.save_turn(turn("recent"))
        await database.log_build("abc123", "demo", "ok")
        await database.log_build("abc123", "demo", "ok")
        await database.db.execute(
            "UPDATE turns SET created_at = '2020-01-01T00:00:00+00:00' WHERE conversation_id = 'old'"
        )
        await database.db.execute(
            "UPDATE builds SET created_at = '2020-01-01T00:00:00+00:00' WHERE id = 1"
        )
        await database.db.commit()
        before = await database.totals()

        assert await database.forget_old_conversations(30) == ["old"]

        cursor = await database.db.execute(
            "SELECT conversation_id, user_message, reply, visitor, receipt, spans FROM turns"
        )
        rows = {(row[0], tuple(row[1:])) for row in await cursor.fetchall()}
        assert ("old", ("", "", "", "{}", "[]")) in rows
        assert any(cid == "recent" and "someone@example.com" in rest[0] for cid, rest in rows)
        assert await database.totals() == before  # the site's own numbers do not shrink
        cursor = await database.db.execute("SELECT COUNT(*) FROM builds")
        assert (await cursor.fetchone())[0] == 1

        # A second sweep finds nothing new, and a forgotten conversation belongs to nobody.
        assert await database.forget_old_conversations(30) == []
        assert (await database.conversation("old"))["visitor"] == ""
    finally:
        await database.close()
