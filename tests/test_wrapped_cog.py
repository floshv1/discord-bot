"""/wrapped: private cards from the frozen snapshot, a share that cannot flood, a release that runs once."""

import datetime as dt
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.cogs.wrapped import cog as wrapped_cog
from bot.cogs.wrapped import rules

OPEN = dt.datetime(2026, 12, 5, 12, tzinfo=rules.PARIS)
BEFORE = dt.datetime(2026, 12, 4, 19, tzinfo=rules.PARIS)
CLOSED = dt.datetime(2027, 2, 2, tzinfo=rules.PARIS)


def interaction(user_id=2):
    i = MagicMock()
    i.user.id = user_id
    i.user.display_name = "Flo"
    i.guild_id = 10
    i.guild.name = "Les Amis"
    i.response.defer = AsyncMock()
    i.response.send_message = AsyncMock()
    i.followup.send = AsyncMock()
    return i


@pytest.fixture
def cog():
    bot = MagicMock()
    bot.config.guild_id = 10
    return wrapped_cog.WrappedCog(bot)


def _text(i) -> str:
    call = i.followup.send.await_args
    return call.args[0] if call.args else call.kwargs.get("content", "")


@pytest.mark.asyncio
@pytest.mark.parametrize(("now", "expected"), [(BEFORE, "20 h"), (CLOSED, "terminé")])
async def test_wrapped_outside_the_window_says_when(cog, now, expected):
    i = interaction()
    with patch.object(wrapped_cog, "now", return_value=now):
        await cog.wrapped.callback(cog, i)
    assert expected in _text(i)
    assert i.followup.send.await_args.kwargs.get("ephemeral") is True


@pytest.mark.asyncio
async def test_wrapped_without_a_line_in_the_snapshot_explains(cog):
    i = interaction()
    with (
        patch.object(wrapped_cog, "now", return_value=OPEN),
        patch.object(wrapped_cog.service, "get_run", AsyncMock(return_value={"period_end": OPEN})),
        patch.object(wrapped_cog.service, "load_stats", AsyncMock(return_value=None)),
    ):
        await cog.wrapped.callback(cog, i)
    assert "pas de Wrapped" in _text(i)


@pytest.mark.asyncio
async def test_wrapped_sends_the_first_card_with_navigation(cog):
    i = interaction()
    stats = rules.finalize({2: {"messages": 300}})[2]
    with (
        patch.object(wrapped_cog, "now", return_value=OPEN),
        patch.object(wrapped_cog.service, "get_run", AsyncMock(return_value={"period_end": OPEN})),
        patch.object(wrapped_cog.service, "load_stats", AsyncMock(return_value=stats)),
        patch.object(cog, "_context", AsyncMock(return_value=MagicMock())),
        patch.object(wrapped_cog.cards, "render_card", return_value=b"png"),
    ):
        await cog.wrapped.callback(cog, i)
    kwargs = i.followup.send.await_args.kwargs
    assert kwargs["ephemeral"] is True
    assert kwargs["file"].filename == "wrapped.png"
    assert isinstance(kwargs["view"], wrapped_cog.WrappedView)


@pytest.mark.asyncio
async def test_release_runs_once(cog):
    run = {"period_end": OPEN, "recap_message_id": 5}
    with (
        patch.object(wrapped_cog, "now", return_value=OPEN),
        patch.object(wrapped_cog.service, "get_run", AsyncMock(return_value=run)),
        patch.object(cog, "release", AsyncMock()) as release,
        patch.object(cog, "post_recap", AsyncMock()) as post,
    ):
        await cog.release_ticker.coro(cog)
    release.assert_not_awaited()
    post.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_recap_that_failed_at_release_is_posted_later(cog):
    run = {"period_end": OPEN, "recap_message_id": None}
    with (
        patch.object(wrapped_cog, "now", return_value=OPEN),
        patch.object(wrapped_cog.service, "get_run", AsyncMock(return_value=run)),
        patch.object(cog, "release", AsyncMock()) as release,
        patch.object(cog, "post_recap", AsyncMock(return_value=True)) as post,
    ):
        await cog.release_ticker.coro(cog)
    release.assert_not_awaited()
    post.assert_awaited_once()


@pytest.mark.asyncio
async def test_avatar_network_error_falls_back_to_initials(cog):
    import aiohttp

    member = MagicMock()
    member.display_avatar.replace.return_value.read = AsyncMock(side_effect=aiohttp.ClientError())
    assert await cog._avatar(member) is None


@pytest.mark.asyncio
async def test_release_waits_for_its_hour(cog):
    with (
        patch.object(wrapped_cog, "now", return_value=BEFORE),
        patch.object(wrapped_cog.service, "get_run", AsyncMock(return_value=None)),
        patch.object(cog, "release", AsyncMock()) as release,
    ):
        await cog.release_ticker.coro(cog)
    release.assert_not_awaited()


@pytest.mark.asyncio
async def test_release_fires_after_its_hour(cog):
    with (
        patch.object(wrapped_cog, "now", return_value=OPEN),
        patch.object(wrapped_cog.service, "get_run", AsyncMock(return_value=None)),
        patch.object(cog, "release", AsyncMock()) as release,
    ):
        await cog.release_ticker.coro(cog)
    release.assert_awaited_once()


def test_share_cooldown(cog):
    assert cog.share_wait(2, at=1000.0) == 0
    cog.mark_shared(2, at=1000.0)
    assert cog.share_wait(2, at=1060.0) == pytest.approx(60.0)
    assert cog.share_wait(2, at=1120.0) == 0
    assert cog.share_wait(3, at=1060.0) == 0


def test_help_lists_wrapped():
    from bot.cogs.help.embeds import build_help_embed

    text = "\n".join(f.value for f in build_help_embed(channels={}, is_mod=False).fields)
    assert "/wrapped" in text


def test_recap_has_three_images_and_only_the_overview_for_an_old_snapshot():
    ctx = wrapped_cog.cards.CardContext(name="Bot", avatar=None, guild_name="S", names={1: "A"})
    full = {
        "members": 2,
        "totals": {"messages": 10, "voice_seconds": 3600},
        "monthly_messages": [0] * 11 + [10],
        "monthly_voice": [0] * 11 + [3600],
        "top_people": {"messages": [[1, 10]], "voice_seconds": [[1, 3600]]},
    }
    names = [name for name, _ in wrapped_cog.WrappedCog._recap_images(full, ctx)]
    assert names == ["wrapped-serveur.png", "wrapped-mois.png", "wrapped-top10.png"]
    assert [n for n, _ in wrapped_cog.WrappedCog._recap_images({"members": 1}, ctx)] == ["wrapped-serveur.png"]
