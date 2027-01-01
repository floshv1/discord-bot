"""/setup status covers the levels, the shop and the rankings, whose channel columns have their own names."""

from unittest.mock import AsyncMock, MagicMock, patch

from bot.cogs.setup import cog as setup_cog

NEW = ("Levels", "Shop", "Rankings")


async def _status(rows):
    bot = MagicMock()
    bot.get_channel.side_effect = lambda cid: MagicMock(mention=f"<#{cid}>", fetch_message=AsyncMock())
    pool = MagicMock()
    pool.fetchrow = AsyncMock(side_effect=lambda sql, _gid: next((r for t, r in rows.items() if f" {t} " in sql), None))
    i = MagicMock(guild_id=1)
    i.response.defer, i.followup.send = AsyncMock(), AsyncMock()
    cog = setup_cog.SetupCog(bot)
    with patch.object(setup_cog, "get_pool", return_value=pool):
        await cog.setup_status.callback(cog, i)
    text = i.followup.send.await_args.kwargs["embed"].description
    return {n: next(line for line in text.splitlines() if n in line) for n in NEW}


async def test_configured_features_show_their_channel():
    lines = await _status({
        "levels_config": {"channel_id": 11},
        "shop_config": {"channel_id": 12, "showcase_message_id": 1},
        "rankings_config": {"channel_id": 13, "xp_message_id": None, "voice_message_id": None, "text_message_id": None},
    })  # fmt: skip
    assert "<#11>" in lines["Levels"] and "<#12>" in lines["Shop"] and "<#13>" in lines["Rankings"]
    assert all(line.startswith("✅") for line in lines.values()), lines  # rankings are empty until the launch


async def test_missing_features_name_their_command():
    lines = await _status({})
    assert "/setup niveaux" in lines["Levels"] and "/setup boutique" in lines["Shop"]
    assert "/setup classements" in lines["Rankings"]


async def test_a_shop_without_a_channel_is_not_called_a_deleted_channel():
    lines = await _status({"shop_config": {"channel_id": None, "showcase_message_id": None}})
    assert "deleted" not in lines["Shop"] and "/setup boutique" in lines["Shop"]
