from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.cogs.music import service


@pytest.mark.asyncio
async def test_record_play_keeps_the_whole_history():
    # The Wrapped reads a year of plays: trimming the table to the last N tracks loses it.
    conn = MagicMock()
    conn.execute = AsyncMock()
    conn.transaction = MagicMock(return_value=AsyncMock())
    acquire = AsyncMock()
    acquire.__aenter__.return_value = conn
    pool = MagicMock()
    pool.acquire = MagicMock(return_value=acquire)
    pool.execute = AsyncMock()

    with patch("bot.cogs.music.service.get_pool", return_value=pool):
        await service.record_play(1, title="Titre", author="Artiste", uri="https://x", artwork=None, requester_id=42)

    sql = [str(c.args[0]) for c in conn.execute.await_args_list + pool.execute.await_args_list]
    assert any("INSERT INTO music_history" in q for q in sql)
    assert not any("DELETE" in q for q in sql)
