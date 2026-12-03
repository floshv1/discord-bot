# Wrapped 2026 — plan d'implémentation

> Exécution : en natif (Claude dans la session), priorités d'abord, puis relecture de la branche.

**But** : le cog `wrapped` décrit par `2026-12-03-wrapped-design.md`, prêt pour le 04/12 à 20 h.

**Architecture** : un instantané calculé une fois (`service.compute_all` → `rules.finalize` →
table `wrapped_stats`), puis des cartes Pillow rendues à la demande depuis cet instantané.

**Pile** : discord.py ≥ 2.4, asyncpg, Pillow ≥ 11, pytest-asyncio. Aucune dépendance nouvelle.

## Contraintes globales

- `RELEASE_AT = 2026-12-04 20:00 Europe/Paris`, `AVAILABLE_UNTIL = 2027-01-31 23:59:59 Europe/Paris`,
  `PERIOD_START = 2026-01-01 00:00 Europe/Paris`, `YEAR = 2026`.
- Sessions vocales plafonnées à 12 h. Maison (`user_id = 0`) et bots exclus.
- Rang affiché : « 1er du serveur » si rang 1 ; « Top X % du serveur » si X = ⌈rang/n·100⌉ ≤ 50 ; sinon rien.
- Requêtes de l'instantané : `timeout=120` (le pool coupe à 15 s).
- Textes en français, tutoiement. Mentions publiques : `AllowedMentions.none()`.
- Admin : `@app_commands.default_permissions(manage_guild=True)`.

## Points d'attention (testés dans la tâche indiquée)

1. Membre sans aucune donnée → message, pas de cartes vides (T1, T4).
2. Session vocale encore ouverte / gonflée par une panne → plafonnée, bornée à `period_end` (T2).
3. Pseudo avec emoji ou très long, avatar absent → la carte se rend (T3).
4. Redémarrage du bot après la sortie → pas de second instantané ni de second récap (T4).
5. Égalité d'archétypes / seuils non atteints → ordre de la liste, puis « Discret mais présent » (T1).

---

### T0 — Correctif historique musique (fait)
Branche renommée `feat/wrapped-2026` ; `music/service.py` ne tronque plus ; `tests/test_music_history.py`.

### T1 — Règles pures : `bot/cogs/wrapped/rules.py`
**Produit** :
- constantes ci-dessus ; `availability(now: datetime) -> Literal["before", "open", "closed"]`
- `flattering_rank(rank: int, n: int) -> str | None`
- `ranks(values: dict[int, float]) -> dict[int, int]` (rang 1 = plus grand ; ex aequo même rang ; valeurs ≤ 0 sans rang)
- `best_streak(days: list[date]) -> int` (jours consécutifs)
- `Archetype(key, emoji, title, phrase, metric, minimum)` ; `ARCHETYPES` (ordre du design) ;
  `pick_archetype(stats: dict, ranks: dict[str, int], n: int) -> Archetype`
  (meilleur percentile parmi ceux qui atteignent leur minimum ; égalité → ordre de la liste ;
  « Oiseau de nuit » exige aussi `messages ≥ 50` et `night_share ≥ 0.2` ; défaut `quiet`)
- `finalize(raw: dict[int, dict]) -> dict[int, dict]` : ajoute `ranks`, `n`, `archetype` à chaque membre
- `has_data(stats: dict) -> bool`
**Tests** (`tests/test_wrapped_rules.py`) : bornes de `availability` (19:59 before / 20:00 open / après le 31/01 closed) ;
`flattering_rank(1,10)=="1er du serveur"`, `(5,10)=="Top 50 % du serveur"`, `(6,10) is None` ;
ex aequo ; `best_streak` avec trou ; archétypes : seuils, égalité, défaut ; `finalize` sur 3 membres.

### T2 — Service : migration + agrégations
**Fichiers** : `bot/db/migrations/035_wrapped.sql` (`wrapped_stats`, `wrapped_runs` avec `period_end`,
`computed_at`, `recap_channel_id`, `recap_message_id`, `summary JSONB`) ; `bot/cogs/wrapped/service.py`.
**Produit** :
- `compute_all(guild_id, start, end, members: set[int]) -> tuple[dict[int, dict], dict]` (stats brutes par membre, résumé serveur)
- `save_snapshot(guild_id, year, period_end, stats, summary)` (remplace tout, une transaction) ;
  `load_stats(guild_id, year, user_id) -> dict | None` ; `get_run(guild_id, year) -> Record | None` ;
  `set_recap(guild_id, year, channel_id, message_id)`
- Clés brutes : `messages, top_channel_id, peak_hour, night_share, voice_seconds, longest_session_seconds,
  buddy_id, buddy_seconds, tracks, top_tracks[[titre, auteur, n]], top_artist, max_balance, bets, best_win,
  worst_loss, net_bets, claims, loldle_wins, loldle_best_streak, loldle_avg_tries, customs_played, customs_organised`
- Résumé : totaux, podiums (vocal, messages, loldle), `top_track`, `top_artist`, `busiest_day`, `top_channel_id`.
- Assemblage pur testable : `assemble(rows_by_query: dict[str, list[dict]], members) -> dict[int, dict]`.
**Tests** (`tests/test_wrapped_service.py`) : `assemble` exclut non-membres et maison ; SQL du vocal contient le plafond
`INTERVAL '12 hours'` et `LEAST(` ; `save_snapshot` fait DELETE puis INSERT dans une transaction (faux pool).

### T3 — Rendu : `bot/cogs/wrapped/cards.py`
**Produit** : `CardContext(name, avatar: bytes | None, guild_name, names: dict[int, str], channels: dict[int, str])` ;
`plan_cards(stats) -> list[str]` (`intro, messages, voice, music, coins, games, title, recap`, cartes sautées selon les données) ;
`render_card(key, stats, ctx, index, total) -> bytes` (PNG 1080×1350) ; `render_server(summary, ctx) -> bytes`.
Police : DejaVu (gras si présent) ; caractères hors police retirés (`clean_text`).
**Tests** (`tests/test_wrapped_cards.py`) : chaque carte → PNG 1080×1350 avec stats extrêmes, pseudo « 🔥🔥 » et 60 caractères,
avatar `None` ; `plan_cards` saute musique si `tracks < 5`, vocal si `voice_seconds == 0`.

### T4 — Discord : `views.py` + `cog.py` + enregistrement
**Produit** : `WrappedView(owner_id, keys, render: Callable[[int], Awaitable[bytes]], on_share)` (◀ ▶ 📤, timeout 14 min) ;
`WrappedCog` : `/wrapped`, groupe `/wrapped-admin` (`apercu [membre]`, `recalculer`, `publier-recap`),
`release_ticker` (`tasks.loop(minutes=1)`). Partage : 1 toutes les 120 s par membre. Cache LRU d'images vidé au recalcul.
Ajout de `"bot.cogs.wrapped.cog"` dans `bot/core/bot.py` ; `/wrapped` dans l'aide (`help/embeds.py`).
**Tests** (`tests/test_wrapped_cog.py`) : `/wrapped` avant/après fenêtre → message ; sans ligne → message « pas de données » ;
ticker : `get_run` déjà présent → aucun calcul ; cooldown de partage.

### T5 — Vérification
`uv run pytest -q`, `uv run ruff check bot tests`, `uv run ruff format --check bot tests` ;
rendu des cartes sur des stats factices, en PNG dans le scratchpad, regardées à l'œil.
