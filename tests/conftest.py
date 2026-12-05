import pytest

from bot.core.discord_utils import reset_render_cache


@pytest.fixture(autouse=True)
def _clear_render_cache():
    """Keep the pinned-card content guard from leaking between tests.

    `edit_if_changed` caches a fingerprint per message id for the life of the process. Test
    fixtures reuse ids (999, 1, ...), so without this one test's render would make the next
    one skip its edit — and still pass, having exercised nothing.
    """
    reset_render_cache()
    yield
    reset_render_cache()


@pytest.fixture(autouse=True)
def _season_open():
    """Tests run in the launched economy unless they say otherwise.

    Before the first season, prod behaves like the old bot (old hint prices, 1000 to start,
    no shop): code everywhere asks `levels.service.active_season`, which would need a database.
    Tests of the pre-launch behaviour patch it to None themselves.
    """
    import datetime as dt
    from unittest.mock import AsyncMock, patch

    from bot.cogs.levels import service

    season = {"id": 1, "number": 1, "started_at": dt.datetime(2027, 1, 1, tzinfo=dt.UTC)}
    with patch.object(service, "active_season", AsyncMock(return_value=season)):
        yield
