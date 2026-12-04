from bot.cogs.help.embeds import build_help_embed


def _text(embed) -> str:
    return "\n".join(f"{f.name}\n{f.value}" for f in embed.fields)


def test_unconfigured_features_are_not_advertised():
    embed = build_help_embed(channels={"currency": None, "betting": None}, is_mod=False)
    text = _text(embed)
    assert "/claim" not in text
    assert "/bet" not in text


def test_configured_feature_lists_its_commands_and_channel():
    embed = build_help_embed(channels={"currency": "#coins"}, is_mod=False)
    text = _text(embed)
    assert "/claim" in text
    assert "/balance" in text
    assert "#coins" in text


def test_betting_surfaces_bet_mine():
    # /bet mine was effectively invisible — nothing in the server named it.
    embed = build_help_embed(channels={"betting": "#bets"}, is_mod=False)
    assert "/bet mine" in _text(embed)


def test_music_is_listed_even_when_it_has_no_channel():
    # The commands work anywhere — only the *output* moves once /setup music has run.
    text = _text(build_help_embed(channels={"music": None}, is_mod=False))
    assert "/play" in text


def test_music_names_its_channel_once_configured():
    # Otherwise a member types /play in one channel and the card silently appears in another.
    text = _text(build_help_embed(channels={"music": "#musique"}, is_mod=False))
    assert "/play" in text
    assert "#musique" in text


def test_members_do_not_see_the_moderation_section():
    embed = build_help_embed(channels={}, is_mod=False)
    assert "/warn" not in _text(embed)


def test_mods_see_the_moderation_section():
    embed = build_help_embed(channels={}, is_mod=True)
    text = _text(embed)
    assert "/warn" in text
    assert "/setup status" in text


def test_always_available_features_show_without_configuration():
    embed = build_help_embed(channels={}, is_mod=False)
    text = _text(embed)
    assert "/birthday set" in text
    assert "/play" in text


def test_help_lists_levels_once_configured():
    assert "/profil" not in _text(build_help_embed(channels={}, is_mod=False))
    text = _text(build_help_embed(channels={"levels": "#niveaux"}, is_mod=False))
    assert "/profil" in text and "#niveaux" in text


def test_mods_see_setup_niveaux():
    assert "/setup niveaux" in _text(build_help_embed(channels={}, is_mod=True))


def test_help_lists_rankings_once_configured():
    assert "Ma position" not in _text(build_help_embed(channels={}, is_mod=False))
    assert "Ma position" in _text(build_help_embed(channels={"rankings": "#classements"}, is_mod=False))
