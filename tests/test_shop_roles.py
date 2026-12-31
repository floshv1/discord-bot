from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from bot.cogs.shop import catalog, roles


class Role(SimpleNamespace):
    __hash__ = object.__hash__  # discord.Role is hashable; edit_role_positions keys on it


def _guild(existing=()):
    guild = MagicMock()
    guild.me = SimpleNamespace(top_role=SimpleNamespace(position=20))
    guild.roles = list(existing)
    ids = iter(range(1000, 1100))

    async def create_role(**kw):
        role = Role(id=next(ids), name=kw["name"], colour=kw["colour"], position=1)
        guild.roles.append(role)
        return role

    guild.create_role = AsyncMock(side_effect=create_role)
    guild.edit_role_positions = AsyncMock()
    return guild


async def test_setup_creates_twelve_roles_below_the_bot():
    guild = _guild([Role(id=1, name="Niveau 10", position=3)])
    ids, created = await roles.ensure_color_roles(guild)
    assert guild.create_role.await_count == 12 and len(created) == 12
    assert set(ids) == {key for key, _, _ in roles.color_entries()}
    kw = guild.create_role.await_args_list[0].kwargs
    assert kw["name"] == "Couleur · Corail" and kw["colour"] == discord.Colour.from_rgb(*catalog.COLORS["corail"][1])
    assert kw["mentionable"] is False and kw["permissions"] == discord.Permissions.none()
    positions = guild.edit_role_positions.await_args.kwargs["positions"]
    assert len(positions) == 12 and all(3 < p < 20 for p in positions.values())


async def test_setup_twice_reuses_roles():
    guild = _guild()
    first, _ = await roles.ensure_color_roles(guild)
    guild.create_role.reset_mock()
    second, created = await roles.ensure_color_roles(guild)
    assert second == first and created == [] and guild.create_role.await_count == 0


async def test_apply_color_keeps_a_single_color_role():
    ids = {"color:corail": 10, "color:menthe": 11, "color_premium:glacier": 12}
    member = MagicMock()
    member.roles = [SimpleNamespace(id=10), SimpleNamespace(id=12), SimpleNamespace(id=99)]
    member.guild.get_role = lambda rid: SimpleNamespace(id=rid)
    member.add_roles, member.remove_roles = AsyncMock(), AsyncMock()

    await roles.apply_color(member, "color:menthe", ids)

    removed = {r.id for r in member.remove_roles.await_args.args}
    assert removed == {10, 12}
    assert [r.id for r in member.add_roles.await_args.args] == [11]


async def test_apply_none_removes_every_color_role():
    member = MagicMock()
    member.roles = [SimpleNamespace(id=10)]
    member.guild.get_role = lambda rid: SimpleNamespace(id=rid)
    member.add_roles, member.remove_roles = AsyncMock(), AsyncMock()
    await roles.apply_color(member, None, {"color:corail": 10})
    member.add_roles.assert_not_awaited()
    assert [r.id for r in member.remove_roles.await_args.args] == [10]


async def test_color_role_failure_rolls_back_the_purchase():
    member = MagicMock()
    member.roles = []
    member.guild.get_role = lambda rid: SimpleNamespace(id=rid)
    member.remove_roles = AsyncMock()
    member.add_roles = AsyncMock(side_effect=discord.Forbidden(MagicMock(status=403), "Missing Permissions"))
    with pytest.raises(roles.ColorRoleError):
        await roles.apply_color(member, "color:corail", {"color:corail": 10})
    # checkout turns the delivery error into a full rollback (tests/test_shop_service.py)
    deliver = roles.color_delivery(member, "color:corail", {"color:corail": 10})
    with pytest.raises(roles.ColorRoleError):
        await deliver(None)


async def test_missing_role_is_a_delivery_error():
    member = MagicMock()
    member.roles = []
    member.guild.get_role = lambda rid: None
    with pytest.raises(roles.ColorRoleError):
        await roles.apply_color(member, "color:corail", {})


async def test_setup_boutique_saves_the_roles_and_warns_about_hierarchy(monkeypatch):
    from bot.cogs.setup import cog as setup_cog

    saved = {}
    monkeypatch.setattr(setup_cog.shop_roles, "ensure_color_roles", AsyncMock(return_value=({"color:corail": 7}, [])))
    monkeypatch.setattr(setup_cog.shop_roles, "set_role_ids", AsyncMock(side_effect=lambda g, ids: saved.update(ids)))
    monkeypatch.setattr(setup_cog.shop_requests, "custom_role_ids", AsyncMock(return_value=[]))
    interaction = MagicMock()
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()
    interaction.guild.id = 1
    interaction.guild.me = SimpleNamespace(top_role=SimpleNamespace(position=5))
    interaction.guild.get_role = lambda rid: SimpleNamespace(id=rid, name="Couleur · Corail", position=9)

    cog = setup_cog.SetupCog(MagicMock())
    await cog.setup_shop.callback(cog, interaction)

    assert saved == {"color:corail": 7}
    text = interaction.followup.send.await_args.args[0]
    assert "Couleur · Corail" in text and "au-dessus" in text
