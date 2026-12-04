from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from bot.cogs.levels import setup as levels_setup


def test_excluded_channels_are_parsed_from_mentions():
    assert levels_setup.parse_channel_mentions("<#12> blabla <#34>  <#12>") == [12, 34]
    assert levels_setup.parse_channel_mentions(None) == []


@pytest.mark.asyncio
async def test_setup_creates_missing_tier_roles_only():
    guild = MagicMock()
    guild.roles = [SimpleNamespace(id=500, name="Niveau 10"), SimpleNamespace(id=501, name="Admin")]
    created = iter(range(1000, 1100))
    guild.create_role = AsyncMock(side_effect=lambda **kw: SimpleNamespace(id=next(created), name=kw["name"]))

    ids, new = await levels_setup.ensure_tier_roles(guild)

    assert guild.create_role.await_count == 9
    assert ids[10] == 500
    assert sorted(ids) == list(range(10, 101, 10))
    assert new == [f"Niveau {n}" for n in range(20, 101, 10)]
    kwargs = guild.create_role.await_args.kwargs
    assert kwargs["hoist"] is False and kwargs["mentionable"] is False


def test_roles_above_the_bot_are_reported():
    me = SimpleNamespace(top_role=SimpleNamespace(position=5))
    roles = {10: SimpleNamespace(position=3, name="Niveau 10"), 20: SimpleNamespace(position=7, name="Niveau 20")}
    assert levels_setup.roles_out_of_reach(me, roles.values()) == ["Niveau 20"]
