"""Requests on Discord: the shop's « Sur demande » page, the forms, the staff card and its buttons."""

import datetime as dt
import re
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from bot.cogs.shop import cog as shop_cog
from bot.cogs.shop import requests, requests_ui
from bot.cogs.shop.views import ShopView

NOW = dt.datetime(2027, 1, 20, 12, 0, tzinfo=dt.UTC)


def _interaction(user_id=1):
    i = MagicMock()
    i.user = SimpleNamespace(id=user_id, display_name="Flo", mention="<@1>")
    i.guild_id = 1
    i.guild = MagicMock(id=1)
    i.response.edit_message = AsyncMock()
    i.response.send_message = AsyncMock()
    i.response.send_modal = AsyncMock()
    i.response.defer = AsyncMock()
    i.response.is_done = MagicMock(return_value=False)
    i.edit_original_response = AsyncMock()
    i.followup.send = AsyncMock()
    return i


def _view(ask=None, balance=10_000, category="couleur"):
    return ShopView(
        owner_id=1, owned={}, balance=balance, open_fitting=AsyncMock(), buy=AsyncMock(), ask=ask, category=category
    )


def _categories(view):
    select = next(c for c in view.walk_children() if isinstance(c, discord.ui.Select))
    return [o.value for o in select.options]


def _ask_buttons(view):
    return [
        b for b in view.walk_children() if isinstance(b, discord.ui.Button) and (b.custom_id or "").startswith("ask:")
    ]


def _texts(view):
    return " ".join(t.content for t in view.walk_children() if isinstance(t, discord.ui.TextDisplay))


def test_shop_view_offers_requests_only_with_ask():
    assert requests_ui.CATEGORY not in _categories(_view())
    assert _categories(_view(ask=AsyncMock()))[-1] == requests_ui.CATEGORY


def test_request_page_lists_the_three_with_prices():
    view = _view(ask=AsyncMock(), balance=10_000, category=requests_ui.CATEGORY)
    buttons = {b.custom_id: b for b in _ask_buttons(view)}
    assert set(buttons) == {"ask:title", "ask:role", "ask:feature"}
    assert "8 000" in buttons["ask:title"].label and "15 000" in buttons["ask:role"].label
    assert "1 500" in buttons["ask:feature"].label
    assert not buttons["ask:title"].disabled and buttons["ask:role"].disabled  # 15 000 > 10 000
    assert "Titre perso" in _texts(view)


async def test_request_button_asks_for_its_kind():
    ask = AsyncMock()
    view = _view(ask=ask, category=requests_ui.CATEGORY)
    button = next(b for b in _ask_buttons(view) if b.custom_id == "ask:feature")
    i = _interaction()
    await button.callback(i)
    ask.assert_awaited_once_with(i, "feature")


@pytest.mark.parametrize(
    ("kind", "limits"),
    [("title", {"texte": 20}), ("role", {"nom": 32, "couleur": 7}),
     ("feature", {"titre": 80, "lien": 200, "texte": 300, "image": 200})],
)  # fmt: skip
def test_modal_fields_per_kind(kind, limits):
    modal = requests_ui.RequestModal(kind, AsyncMock())
    inputs = {c.custom_id: c for c in modal.children if isinstance(c, discord.ui.TextInput)}
    assert {name: field.max_length for name, field in inputs.items()} == limits


async def test_modal_hands_its_fields_over():
    on_submit = AsyncMock()
    modal = requests_ui.RequestModal("title", on_submit)
    next(c for c in modal.children if isinstance(c, discord.ui.TextInput))._value = "Le Roi"
    i = _interaction()
    await modal.on_submit(i)
    on_submit.assert_awaited_once_with(i, {"texte": "Le Roi"})


def test_request_button_round_trips_its_id():
    button = requests_ui.RequestButton("accept", 42)
    match = re.fullmatch(requests_ui.RequestButton.__discord_ui_compiled_template__, button.custom_id)
    assert match and (match["action"], match["id"]) == ("accept", "42")
    view = requests_ui.staff_view(42)
    assert {c.custom_id for c in view.children} == {"shopreq:accept:42", "shopreq:refuse:42"}
    assert view.timeout is None


def _request(kind="title", content=None, rid=7):
    return requests.Request(rid, 1, 1, kind, content or {"texte": "Le Roi"}, 8000, "pending", NOW)


def test_staff_embed_shows_the_content_as_written():
    embed = requests_ui.staff_embed(_request("role", {"nom": "@everyone", "couleur": "#ff8800"}), "Flo")
    text = (embed.title or "") + " ".join(f.value or "" for f in embed.fields)
    assert "@everyone" in text and "#ff8800" in text and "Rôle perso" in text
    assert embed.colour == discord.Colour.from_rgb(255, 136, 0)


def _no_mentions(kwargs):
    am = kwargs["allowed_mentions"]
    return am.everyone is False and am.roles is False and am.users is False


def _cog():
    bot = MagicMock()
    bot.user = SimpleNamespace(id=999)
    return shop_cog.ShopCog(bot)


async def test_submit_request_posts_to_staff_without_mentions():
    cog = _cog()
    staff = MagicMock()
    staff.id = 55
    staff.send = AsyncMock(return_value=SimpleNamespace(id=66))
    out = requests.Outcome(True, request=_request("title", {"texte": "@everyone <@&1>"}), balance=2000)
    with (
        patch.object(cog, "shop_channel", AsyncMock(return_value=staff)),
        patch.object(shop_cog.requests, "submit", AsyncMock(return_value=out)) as submit,
        patch.object(shop_cog.requests, "set_staff_message", AsyncMock()) as stored,
    ):
        i = _interaction()
        await cog.submit_request(i, "title", {"texte": "@everyone <@&1>"})
    assert submit.await_args.args[:3] == (1, 1, "title")
    assert _no_mentions(staff.send.await_args.kwargs)
    stored.assert_awaited_once_with(7, 55, 66)
    reply = i.followup.send.await_args
    assert reply.kwargs["ephemeral"] and "8 000" in reply.args[0]


async def test_submit_request_refusal_is_explained():
    cog = _cog()
    with (
        patch.object(cog, "shop_channel", AsyncMock(return_value=MagicMock())),
        patch.object(shop_cog.requests, "submit", AsyncMock()) as submit,
    ):
        i = _interaction()
        await cog.submit_request(i, "role", {"nom": "Roi", "couleur": "rouge"})
    submit.assert_not_awaited()
    assert "#RRGGBB" in i.followup.send.await_args.args[0]


async def test_submit_request_when_staff_cannot_be_reached_refunds():
    cog = _cog()
    staff = MagicMock()
    staff.send = AsyncMock(side_effect=discord.HTTPException(MagicMock(status=403), "nope"))
    out = requests.Outcome(True, request=_request(), balance=2000)
    with (
        patch.object(cog, "shop_channel", AsyncMock(return_value=staff)),
        patch.object(shop_cog.requests, "submit", AsyncMock(return_value=out)),
        patch.object(shop_cog.requests, "refuse", AsyncMock()) as refuse,
    ):
        i = _interaction()
        await cog.submit_request(i, "title", {"texte": "Le Roi"})
    assert refuse.await_args.args[:2] == (7, 999)
    assert "remboursé" in i.followup.send.await_args.args[0]


async def test_no_staff_channel_means_no_category():
    cog = _cog()
    i = _interaction()
    with (
        patch.object(shop_cog.levels_service, "active_season", AsyncMock(return_value=SimpleNamespace(id=1))),
        patch.object(shop_cog.service, "owned", AsyncMock(return_value={})),
        patch.object(shop_cog.currency_service, "get_balance", AsyncMock(return_value=0)),
        patch.object(cog, "shop_channel", AsyncMock(return_value=None)),
    ):
        await cog.shop.callback(cog, i)
    view = i.response.send_message.await_args.kwargs["view"]
    assert view.ask is None


# --- decisions and deliveries (task 4) -------------------------------------------------------------


class Role(SimpleNamespace):
    __hash__ = object.__hash__


def _guild(member=True):
    guild = MagicMock()
    guild.id = 1
    guild.me = SimpleNamespace(top_role=SimpleNamespace(position=20))
    roles_by_id: dict[int, Role] = {}

    async def create_role(**kw):
        role = Role(id=500 + len(roles_by_id), position=1, edit=AsyncMock(), **kw)
        roles_by_id[role.id] = role
        return role

    guild.create_role = AsyncMock(side_effect=create_role)
    guild.edit_role_positions = AsyncMock()
    guild.get_role = lambda rid: roles_by_id.get(rid)
    m = None
    if member:
        m = MagicMock(display_name="Flo", roles=[])
        m.add_roles = AsyncMock()
        m.send = AsyncMock()
    guild.get_member = lambda uid: m
    return guild, m, roles_by_id


class Conn:
    def __init__(self):
        self.calls = []

    async def execute(self, *args):
        self.calls.append(args)


def _accepting(cog, request):
    """Run requests.accept for real around the delivery, without a database."""

    async def accept(request_id, moderator_id, deliver):
        try:
            await deliver(Conn(), request)
        except Exception as exc:
            return requests.Outcome(False, "delivery", request=request, detail=str(exc))
        return requests.Outcome(True, request=request)

    return patch.object(shop_cog.requests, "accept", AsyncMock(side_effect=accept))


def _staff_click(guild):
    i = _interaction(user_id=99)
    i.user = SimpleNamespace(id=99, display_name="Modo")
    i.guild = guild
    i.guild_id = 1
    return i


def _season():
    return patch.object(shop_cog.levels_service, "active_season", AsyncMock(return_value=SimpleNamespace(id=1)))


async def test_accept_title_stores_it_and_tells_the_member():
    cog = _cog()
    guild, member, _ = _guild()
    cog.bot.get_guild = lambda gid: guild
    request = _request("title", {"texte": "Le Roi"})
    with (
        _season(),
        _accepting(cog, request),
        patch.object(shop_cog.requests, "store_title", AsyncMock()) as store,
        patch.object(cog, "close_card", AsyncMock()) as close,
    ):
        i = _staff_click(guild)
        await cog.accept_request(i, 7)
    assert store.await_args.args[1:] == (1, 1, "Le Roi")
    assert close.await_args.args[1] == "accepted" and "Modo" in close.await_args.args[2]
    assert "Le Roi" in member.send.await_args.args[0]
    assert _no_mentions(member.send.await_args.kwargs)


async def test_accept_role_creates_it_above_colours():
    cog = _cog()
    guild, member, made = _guild()
    request = _request("role", {"nom": "Chevalier", "couleur": "#ff8800"})
    with (
        _season(),
        _accepting(cog, request),
        patch.object(shop_cog.requests, "custom_role_id", AsyncMock(return_value=None)),
        patch.object(shop_cog.requests, "set_custom_role", AsyncMock()) as saved,
        patch.object(cog, "close_card", AsyncMock()),
    ):
        await cog.accept_request(_staff_click(guild), 7)
    kw = guild.create_role.await_args.kwargs
    assert kw["name"] == "Chevalier" and kw["colour"] == discord.Colour.from_rgb(255, 136, 0)
    assert kw["permissions"] == discord.Permissions.none() and kw["mentionable"] is False and kw["hoist"] is False
    role = made[500]
    assert guild.edit_role_positions.await_args.kwargs["positions"] == {role: 19}
    member.add_roles.assert_awaited_once()
    assert saved.await_args.args[1:] == (1, 1, 500)


async def test_second_role_request_edits_the_same_role():
    cog = _cog()
    guild, member, made = _guild()
    old = Role(id=77, position=3, edit=AsyncMock())
    made[77] = old
    member.roles = [old]
    request = _request("role", {"nom": "Duc", "couleur": "#00ff00"})
    with (
        _season(),
        _accepting(cog, request),
        patch.object(shop_cog.requests, "custom_role_id", AsyncMock(return_value=77)),
        patch.object(shop_cog.requests, "set_custom_role", AsyncMock()),
        patch.object(cog, "close_card", AsyncMock()),
    ):
        await cog.accept_request(_staff_click(guild), 7)
    guild.create_role.assert_not_awaited()
    assert old.edit.await_args.kwargs["name"] == "Duc"
    member.add_roles.assert_not_awaited()


async def test_role_delivery_refused_keeps_it_pending():
    cog = _cog()
    guild, member, _ = _guild()
    guild.create_role = AsyncMock(side_effect=discord.Forbidden(MagicMock(status=403), "Missing Permissions"))
    request = _request("role", {"nom": "Chevalier", "couleur": "#ff8800"})
    with (
        _season(),
        _accepting(cog, request),
        patch.object(shop_cog.requests, "custom_role_id", AsyncMock(return_value=None)),
        patch.object(cog, "close_card", AsyncMock()) as close,
    ):
        i = _staff_click(guild)
        await cog.accept_request(i, 7)
    close.assert_not_awaited()
    member.send.assert_not_awaited()
    text = i.followup.send.await_args.args[0]
    assert "Gérer les rôles" in text and "attente" in text


async def test_role_for_a_member_who_left_is_not_delivered():
    cog = _cog()
    guild, _, _ = _guild(member=False)
    request = _request("role", {"nom": "Chevalier", "couleur": "#ff8800"})
    with _season(), _accepting(cog, request), patch.object(cog, "close_card", AsyncMock()) as close:
        i = _staff_click(guild)
        await cog.accept_request(i, 7)
    guild.create_role.assert_not_awaited()
    close.assert_not_awaited()
    assert "quitté" in i.followup.send.await_args.args[0]


async def test_accept_feature_posts_to_vitrine_with_a_thread():
    cog = _cog()
    guild, member, _ = _guild()
    post = MagicMock()
    post.create_thread = AsyncMock()
    vitrine = MagicMock()
    vitrine.send = AsyncMock(return_value=post)
    content = {"titre": "@everyone regardez", "lien": "https://youtu.be/x", "texte": "<@&1>", "image": ""}
    request = _request("feature", content)
    with (
        _season(),
        _accepting(cog, request),
        patch.object(cog, "shop_channel", AsyncMock(return_value=vitrine)),
        patch.object(cog, "close_card", AsyncMock()),
    ):
        await cog.accept_request(_staff_click(guild), 7)
    sent = vitrine.send.await_args.kwargs
    assert _no_mentions(sent) and sent["embed"].title == "@everyone regardez"
    assert post.create_thread.await_args.kwargs["name"] == "@everyone regardez"


async def test_feature_without_vitrine_is_not_delivered():
    cog = _cog()
    guild, _, _ = _guild()
    request = _request("feature", {"titre": "Ma vidéo", "lien": "", "texte": "", "image": ""})
    with (
        _season(),
        _accepting(cog, request),
        patch.object(cog, "shop_channel", AsyncMock(return_value=None)),
        patch.object(cog, "close_card", AsyncMock()) as close,
    ):
        i = _staff_click(guild)
        await cog.accept_request(i, 7)
    close.assert_not_awaited()
    assert "vitrine" in i.followup.send.await_args.args[0]


async def test_already_decided_is_said_so():
    cog = _cog()
    guild, _, _ = _guild()
    decided = requests.Outcome(False, "decided", request=_request())
    with _season(), patch.object(shop_cog.requests, "accept", AsyncMock(return_value=decided)):
        i = _staff_click(guild)
        await cog.accept_request(i, 7)
    assert "déjà" in i.followup.send.await_args.args[0].lower()


async def test_refuse_dms_the_reason():
    cog = _cog()
    guild, member, _ = _guild()
    cog.bot.get_guild = lambda gid: guild
    out = requests.Outcome(True, request=_request("title", {"texte": "Le Roi"}))
    with (
        patch.object(shop_cog.requests, "refuse", AsyncMock(return_value=out)) as refuse,
        patch.object(cog, "close_card", AsyncMock()) as close,
    ):
        i = _staff_click(guild)
        await cog.refuse_request(i, 7, "trop long")
    assert refuse.await_args.args == (7, 99, "trop long")
    assert close.await_args.args[1] == "refused" and "trop long" in close.await_args.args[2]
    dm = member.send.await_args.args[0]
    assert "trop long" in dm and "8 000" in dm


async def test_close_card_survives_a_deleted_staff_message():
    cog = _cog()
    channel = MagicMock()
    channel.fetch_message = AsyncMock(side_effect=discord.NotFound(MagicMock(status=404), "Unknown Message"))
    cog.bot.get_channel = lambda cid: channel
    request = requests.Request(7, 1, 1, "title", {"texte": "x"}, 8000, "expired", NOW, 55, 66)
    await cog.close_card(request, "expired", "⌛")  # no exception


async def test_expiry_refunds_closes_and_tells():
    cog = _cog()
    guild, member, _ = _guild()
    cog.bot.get_guild = lambda gid: guild
    expired = [_request("feature", {"titre": "x", "lien": "", "texte": "", "image": ""})]
    with (
        patch.object(shop_cog.requests, "expire_due", AsyncMock(return_value=expired)),
        patch.object(cog, "close_card", AsyncMock()) as close,
    ):
        await cog.expire_requests(1)
    assert close.await_args.args[1] == "expired"
    assert "48 h" in member.send.await_args.args[0]


async def test_hourly_expires_even_before_the_season():
    cog = _cog()
    with (
        patch.object(shop_cog.levels_service, "active_season", AsyncMock(return_value=None)),
        patch.object(cog, "expire_requests", AsyncMock()) as expire,
    ):
        await cog.hourly(1)
    expire.assert_awaited_once_with(1)


async def test_member_leaving_drops_their_role():
    cog = _cog()
    role = MagicMock()
    role.delete = AsyncMock()
    member = MagicMock(id=1)
    member.guild.id = 1
    member.guild.get_role = lambda rid: role if rid == 77 else None
    with patch.object(shop_cog.requests, "drop_custom_role", AsyncMock(return_value=77)):
        await cog.on_member_remove(member)
    role.delete.assert_awaited_once()


async def test_colour_roles_stay_below_custom_roles():
    from bot.cogs.shop import roles

    guild, _, made = _guild()
    custom = Role(id=77, position=4)
    made[77] = custom
    guild.roles = []
    ids, _ = await roles.ensure_color_roles(guild, above=[77])
    positions = guild.edit_role_positions.await_args.kwargs["positions"]
    assert positions[custom] == 19
    assert max(p for r, p in positions.items() if r is not custom) < 19


async def test_setup_shop_stores_staff_and_vitrine(monkeypatch):
    from bot.cogs.setup import cog as setup_cog

    ensure = AsyncMock(return_value=({}, []))
    monkeypatch.setattr(setup_cog.shop_roles, "ensure_color_roles", ensure)
    monkeypatch.setattr(setup_cog.shop_roles, "set_role_ids", AsyncMock())
    monkeypatch.setattr(setup_cog.shop_requests, "custom_role_ids", AsyncMock(return_value=[77]))
    pool = MagicMock()
    pool.execute = AsyncMock()
    monkeypatch.setattr(setup_cog, "get_pool", lambda: pool)
    interaction = MagicMock()
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()
    interaction.guild.id = 1
    interaction.guild.me = SimpleNamespace(top_role=SimpleNamespace(position=5))
    interaction.guild.get_role = lambda rid: None
    staff, vitrine = MagicMock(id=55, mention="#staff"), MagicMock(id=66, mention="#vitrine")

    cog = setup_cog.SetupCog(MagicMock())
    await cog.setup_shop.callback(cog, interaction, None, staff, vitrine)

    assert ensure.await_args.kwargs["above"] == [77]
    assert (1, 55, 66) == pool.execute.await_args.args[1:]
    text = interaction.followup.send.await_args.args[0]
    assert "#staff" in text and "#vitrine" in text


# --- final review fixes ------------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _known_request():
    with patch.object(shop_cog.requests, "get", AsyncMock(return_value=_request())):
        yield


@pytest.mark.parametrize("who", ["no_permission", "requester"])
async def test_only_another_moderator_can_decide(who):
    cog = _cog()
    guild, _, _ = _guild()
    i = _staff_click(guild)
    if who == "no_permission":
        i.permissions = discord.Permissions.none()
    else:
        i.user = SimpleNamespace(id=1, display_name="Flo")  # the requester, even a moderator
        i.permissions = discord.Permissions(manage_roles=True)
    with _season(), patch.object(shop_cog.requests, "accept", AsyncMock()) as accept, \
            patch.object(shop_cog.requests, "refuse", AsyncMock()) as refuse:  # fmt: skip
        await cog.accept_request(i, 7)
        await cog.refuse_request(i, 7, "non")
    accept.assert_not_awaited()
    refuse.assert_not_awaited()


async def test_refuse_answers_through_a_deferred_reply():
    cog = _cog()
    guild, _, _ = _guild()
    cog.bot.get_guild = lambda gid: guild
    out = requests.Outcome(True, request=_request())
    with (
        patch.object(shop_cog.requests, "refuse", AsyncMock(return_value=out)),
        patch.object(cog, "close_card", AsyncMock()),
    ):
        i = _staff_click(guild)
        await cog.refuse_request(i, 7, "non")
    i.response.defer.assert_awaited_once()
    assert "remboursé" in i.followup.send.await_args.args[0]


async def test_submit_defers_before_the_slow_part():
    cog = _cog()
    staff = MagicMock(id=55)
    staff.send = AsyncMock(return_value=SimpleNamespace(id=66))
    out = requests.Outcome(True, request=_request(), balance=2000)
    with (
        patch.object(cog, "shop_channel", AsyncMock(return_value=staff)),
        patch.object(shop_cog.requests, "submit", AsyncMock(return_value=out)),
        patch.object(shop_cog.requests, "set_staff_message", AsyncMock()),
    ):
        i = _interaction()
        await cog.submit_request(i, "title", {"texte": "Le Roi"})
    i.response.defer.assert_awaited_once()
    assert "8 000" in i.followup.send.await_args.args[0]


async def test_a_half_made_role_is_deleted():
    from bot.cogs.shop import roles

    guild, member, made = _guild()
    member.add_roles = AsyncMock(side_effect=discord.Forbidden(MagicMock(status=403), "Missing Permissions"))
    deleted = AsyncMock()

    async def create_role(**kw):
        role = Role(id=500, position=1, delete=deleted, **kw)
        made[500] = role
        return role

    guild.create_role = AsyncMock(side_effect=create_role)
    with pytest.raises(discord.Forbidden):
        await roles.custom_role(guild, member, "Chevalier", "#ff8800", None)
    deleted.assert_awaited_once()
