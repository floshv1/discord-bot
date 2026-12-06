import io
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest
from PIL import Image

from bot.cogs.currency import service as currency_service
from bot.cogs.rankings import cog as rankings_cog
from bot.cogs.rankings import podium
from bot.cogs.rankings.podium import PodiumEntry


def _entry(n):
    return PodiumEntry(name=f"Membre {n}", color=(247, 245, 240), value=f"{n * 100} XP", avatar=None)


def test_podium_with_two_entries_renders():
    data = podium.render_podium("SAISON 1", "Niveaux", [_entry(1), _entry(2)], "Mis à jour chaque heure")
    assert Image.open(io.BytesIO(data)).size == (podium.WIDTH, podium.HEIGHT)


def test_full_podium_renders():
    assert podium.render_podium("SAISON 1", "Niveaux", [_entry(n) for n in range(1, 6)], "")[:4] == b"\x89PNG"


def test_empty_podium_says_so():
    assert podium.slots([]) == []
    assert podium.EMPTY == "Personne pour l'instant"
    assert podium.render_podium("SAISON 1", "Niveaux", [], "")[:4] == b"\x89PNG"


def test_slots_put_first_in_the_middle():
    names = [s[0].name for s in podium.slots([_entry(n) for n in range(1, 4)])]
    assert names == ["Membre 2", "Membre 1", "Membre 3"]


def _cog():
    bot = MagicMock()
    bot.config.guild_id = 1
    return rankings_cog.RankingsCog(bot)


@pytest.mark.asyncio
async def test_voice_week_excludes_afk_channel():
    pool = MagicMock()
    pool.fetch = AsyncMock(return_value=[])
    with patch.object(rankings_cog, "get_pool", return_value=pool):
        await rankings_cog.voice_week(1, 555)
    sql, *args = pool.fetch.await_args.args
    assert "channel_id <> $2" in sql and args[1] == 555


@pytest.mark.asyncio
async def test_coins_board_skips_the_house():
    pool = MagicMock()
    pool.fetch = AsyncMock(return_value=[])
    with patch.object(rankings_cog, "get_pool", return_value=pool):
        await rankings_cog.coins_top(1)
    sql, *args = pool.fetch.await_args.args
    assert "user_id <> $2" in sql and args[1] == currency_service.HOUSE_USER_ID


@pytest.mark.asyncio
async def test_my_position_when_unranked():
    guild = MagicMock()
    with patch.object(rankings_cog.service, "rank_of", AsyncMock(return_value=None)):
        assert await rankings_cog.my_position(guild, 1, 42) == "Tu n'as pas encore d'XP cette saison."


@pytest.mark.asyncio
async def test_my_position_names_the_next_member():
    guild = MagicMock()
    guild.get_member.return_value = MagicMock(display_name="Kiwi")
    with (
        patch.object(rankings_cog.service, "rank_of", AsyncMock(return_value=(3, 900))),
        patch.object(
            rankings_cog.service,
            "top_season",
            AsyncMock(
                return_value=[
                    {"user_id": 1, "xp": 2000},
                    {"user_id": 7, "xp": 1000},
                    {"user_id": 42, "xp": 900},
                ]
            ),
        ),
    ):
        text = await rankings_cog.my_position(guild, 1, 42)
    assert text == "Tu es 3e en saison (900 XP), à 100 XP de Kiwi."


@pytest.mark.asyncio
async def test_first_place_has_nobody_to_chase():
    with (
        patch.object(rankings_cog.service, "rank_of", AsyncMock(return_value=(1, 900))),
        patch.object(rankings_cog.service, "top_season", AsyncMock(return_value=[{"user_id": 42, "xp": 900}])),
    ):
        assert await rankings_cog.my_position(MagicMock(), 1, 42) == "Tu es 1er en saison (900 XP)."


@pytest.mark.asyncio
async def test_setup_rankings_retires_old_boards():
    pool = MagicMock()
    pool.execute = AsyncMock()
    with patch.object(rankings_cog, "get_pool", return_value=pool):
        await rankings_cog.retire_old_boards(1)
    sqls = [c.args[0] for c in pool.execute.await_args_list]
    assert any("DELETE FROM voice_leaderboard" in s for s in sqls)
    # The currency row also holds the claim panel: only its two boards are detached.
    currency = next(s for s in sqls if "currency_leaderboard" in s)
    assert currency.startswith("UPDATE") and "message_id = NULL" in currency and "pnl_message_id = NULL" in currency


class _NotFound:
    status = 404
    reason = "Not Found"


@pytest.mark.asyncio
async def test_deleted_message_is_recreated():
    channel = MagicMock()
    channel.fetch_message = AsyncMock(side_effect=discord.NotFound(_NotFound(), "unknown message"))
    channel.send = AsyncMock(return_value=MagicMock(id=99))
    assert await rankings_cog.publish(channel, 10, content="x") == 99
    channel.send.assert_awaited_once()


@pytest.mark.asyncio
async def test_existing_message_is_edited():
    message = MagicMock()
    message.edit = AsyncMock()
    channel = MagicMock()
    channel.fetch_message = AsyncMock(return_value=message)
    channel.send = AsyncMock()
    assert await rankings_cog.publish(channel, 10, content="x") == 10
    message.edit.assert_awaited_once()
    channel.send.assert_not_awaited()


def test_podium_entry_with_frame_and_title_renders():
    from bot.cogs.shop import catalog

    entries = [
        PodiumEntry(f"Membre {n}", (247, 245, 240), "1 XP", None, frame=catalog.FRAMES["neon"], title="Stratège")
        for n in range(1, 6)
    ]
    assert podium.render_podium("SAISON 1", "Niveaux", entries, "")[:4] == b"\x89PNG"


@pytest.mark.asyncio
async def test_voice_week_counts_only_the_part_inside_the_window():
    # A session started 8 days ago and still running counts its last 7 days, not nothing.
    pool = MagicMock()
    pool.fetch = AsyncMock(return_value=[])
    with patch.object(rankings_cog, "get_pool", return_value=pool):
        await rankings_cog.voice_week(1, 555)
    sql = pool.fetch.await_args.args[0]
    assert "GREATEST(started_at" in sql and "COALESCE(ended_at, NOW()) >" in sql
