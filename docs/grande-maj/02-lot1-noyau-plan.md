# Lot 1 (noyau) — niveaux, saisons, gains, profil, classements : plan d'implémentation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** livrer le socle de la grande MAJ : XP et niveaux (saison + global), rôles de niveau,
saisons avec remise à zéro, nouveaux gains de pièces, `/profil` en image et `#classements` en images.

**Architecture:** un module de dessin commun `bot/render/` (extrait du Wrapped), un cog `levels`
(règles pures, service SQL, cog Discord, cartes), un cog `profile`, un cog `rankings`. Tout est
inactif tant qu'aucune saison n'est ouverte : le déploiement ne change rien avant
`/saison-admin lancer`.

**Tech Stack:** Python 3.13, discord.py 2.7.1, asyncpg, Pillow, pytest (+ pytest-asyncio, mocks
`AsyncMock`/`MagicMock` comme `tests/test_currency_service.py`), ruff.

**Spec:** `docs/grande-maj/02-economie-niveaux-design.md` (§ 1, 2, 3, 7 et 9 ; lot 1 du § 10).

## Global Constraints

- Textes affichés aux membres **en français** ; commentaires de code en anglais comme le reste du dépôt.
- **Pas de commit par l'exécutant** : le propriétaire commite et pousse (CLAUDE.md). Les étapes
  « Commit » de ce plan sont remplacées par « suite verte + ruff propre ».
- Branche : `feat/niveaux-lot1`, partant de `main` si `feat/salons-paris-forum` y est mergée,
  sinon de `feat/salons-paris-forum`. Migrations numérotées à partir de **037**.
- XP message **20**, au plus **1 fois par 60 s** par membre ; ignoré si `len(content.strip()) < 5`
  et aucune pièce jointe.
- XP vocal : minute `m` du jour (0 = première) → 1 XP si `m < 120` ; 1 XP si `120 ≤ m < 360` et
  `m` pair ; 0 sinon. Seulement si le salon compte **au moins 2 membres éligibles** (non-bot, ni
  `self_deaf` ni `deaf`), et jamais dans le salon AFK de la guilde.
- Courbe : `cout(n) = 200 × 1,1^(n-1)` XP pour passer du niveau `n-1` au niveau `n`.
- Palier de saison : **niveau × 20** pièces, raison de grand livre `level_reward:<saison>:<niveau>`.
- Rôles de niveau aux **multiples de 10** du niveau **global** (10 à 100) ; un seul gardé, le plus haut.
- LoLdle : 150 si `tries ≤ 3`, 100 si `tries ≤ 6`, 50 sinon ; + 10 par jour de série en cours
  (jour courant exclu), plafond + 100 ; raison `loldle_win:<jour ISO>`.
- Anniversaire : 500 pièces, raison `birthday:<année>`.
- `STARTING_BALANCE = 0`. La banque (`HOUSE_USER_ID = 0`) n'est **jamais** remise à zéro.
- Jour = jour civil `Europe/Paris`. Toute publication du bot : `allowed_mentions=AllowedMentions.none()`.
- Anti-spoil : le profil n'affiche ni compteur de messages, ni heures de vocal, ni morceau, ni duo.
- Images 1080×1350 (profil, podiums) et 1080×540 (carte de niveau), dessinées avec `bot/render/`.

## Review Focus

1. Redémarrage du bot en milieu de journée : le compteur de minutes vocales du jour continue (pas
   de nouvelles 120 minutes « pleines »). → Task 4, `test_voice_minutes_survive_a_restart`.
2. Plusieurs niveaux franchis d'un coup (gros ajout admin, rattrapage) : chaque niveau de saison
   payé une fois, rôle = le plus haut palier atteint. → Task 4, `test_jumping_three_levels_pays_each_once`.
3. Rôle impossible à donner (hiérarchie, membre parti) : on journalise, la boucle continue. →
   Task 4, `test_forbidden_role_does_not_stop_the_loop`.
4. `/saison-admin lancer` relancé, ou lancé avec un pari ouvert : refus clair, rien ne bouge ;
   banque intacte. → Task 6, `test_launch_refuses_open_markets`, `test_launch_twice_is_refused`,
   `test_reset_skips_the_house`.
5. Victoire LoLdle notifiée deux fois ou datée d'avant la saison : payée une fois, ou pas du tout.
   → Task 7, `test_sweep_pays_each_win_once`, `test_wins_before_the_season_are_not_paid`.

---

## Fichiers

| Fichier | Rôle |
|---|---|
| `bot/render/__init__.py`, `bot/render/core.py` | polices, `clean_text`, dégradé, rectangle arrondi translucide, barre, pastille, avatar rond avec cadre, fond splash |
| `bot/cogs/wrapped/cards.py`, `bot/cogs/loldle/images.py` | importent `bot/render` (plus de copie locale) |
| `bot/cogs/levels/rules.py` | règles pures : courbe, éligibilité, XP vocal, paliers, récompenses |
| `bot/cogs/levels/service.py` | SQL : saison active, ajout d'XP, minutes vocales, config, classements |
| `bot/cogs/levels/cards.py` | carte de montée de niveau (1080×540) |
| `bot/cogs/levels/cog.py` | écoute des messages, boucle vocale, montées de niveau, `/saison-admin`, `/xp-admin` |
| `bot/cogs/levels/seasons.py` | lancement et fin de saison (transactions) |
| `bot/cogs/loldle/rewards.py` | gains LoLdle : calcul pur + balayage idempotent |
| `bot/cogs/profile/card.py`, `bot/cogs/profile/cog.py` | `/profil` |
| `bot/cogs/rankings/podium.py`, `bot/cogs/rankings/cog.py` | `#classements` : podiums, texte, « Ma position » |
| `bot/db/migrations/037_levels.sql`, `038_rankings.sql` | tables |
| `bot/cogs/setup/cog.py` | `/setup niveaux`, `/setup classements` |
| `bot/core/bot.py`, `bot/cogs/help/embeds.py` | enregistrement des cogs, aide |

---

### Task 1: module de dessin commun `bot/render/`

**Files:**
- Create: `bot/render/__init__.py`, `bot/render/core.py`
- Modify: `bot/cogs/wrapped/cards.py` (supprimer `font`, `clean_text`, `_gradient` locaux, importer), `bot/cogs/loldle/images.py` (`_avatar_image` → `render.avatar_disc`)
- Test: `tests/test_render.py`

**Interfaces:**
- Produces (`bot.render`) :
  - `font(size: int, bold: bool = False) -> ImageFont` ; `clean_text(text: str) -> str` (déplacés tels quels)
  - `gradient(top: RGB, bottom: RGB, size=(1080, 1350)) -> Image` (RGBA)
  - `rounded(img: Image, box, fill: RGB | RGBA, radius=24, outline: RGB | None = None, width=0) -> None` — une couleur à 4 composantes est **fusionnée** (calque + `alpha_composite`), pas recopiée
  - `progress_bar(img, x, y, w, h, fraction: float, color: RGB) -> None` (fraction bornée à [0, 1])
  - `chip(img, x, y, text, fg, bg, size=28) -> int` (renvoie le x suivant)
  - `avatar_disc(avatar: bytes | None, size: int, name: str, frame: RGB | None = None) -> Image` — initiale sur fond coloré si l'avatar manque ou est illisible ; anneau de couleur `frame` si fourni
  - `splash_background(splash: bytes | None, base: RGB, size=(1080, 1350)) -> Image` (fondu vers `base`)
  - `to_png(img: Image) -> bytes`
- Consumes : rien.

- [ ] **Step 1: tests** dans `tests/test_render.py` :
  - `test_translucent_fill_blends_instead_of_overwriting` : sur un fond `(0, 0, 0, 255)`, `rounded(img, box, (255, 255, 255, 40))` donne un pixel du centre dont la composante R est entre 30 et 50 (et non 255).
  - `test_avatar_falls_back_to_an_initial` : `avatar_disc(b"pas une image", 100, "Flosh")` renvoie une image 100×100 sans lever.
  - `test_avatar_frame_draws_a_ring` : avec `frame=(232, 185, 49)`, le pixel du bord haut-centre de l'image est cette couleur.
  - `test_progress_bar_clamps` : `fraction=1.7` ne dessine pas au-delà de `x + w`.
  - `test_wrapped_and_loldle_use_the_shared_module` : `bot.cogs.wrapped.cards.font is bot.render.font`.
- [ ] **Step 2:** `uv run pytest tests/test_render.py -q` → échec (`ModuleNotFoundError: bot.render`).
- [ ] **Step 3:** implémenter `bot/render/core.py` (réexporté par `__init__`) ; brancher Wrapped et LoLdle dessus.
- [ ] **Step 4:** `uv run pytest -q` → tout passe (les tests Wrapped et LoLdle existants inclus) ; `uv run ruff check bot tests` propre.

---

### Task 2: règles pures des niveaux

**Files:**
- Create: `bot/cogs/levels/__init__.py`, `bot/cogs/levels/rules.py`
- Test: `tests/test_levels_rules.py`

**Interfaces:**
- Produces (`bot.cogs.levels.rules`) :
  - constantes `MESSAGE_XP = 20`, `MESSAGE_COOLDOWN = 60`, `MIN_CHARS = 5`, `FULL_VOICE_MINUTES = 120`, `MAX_VOICE_MINUTES = 360`, `ROLE_TIERS = tuple(range(10, 101, 10))`, `LEVEL_REWARD_PER_LEVEL = 20`
  - `cost(level: int) -> int` (arrondi à l'entier inférieur, `level ≥ 1`)
  - `level_of(xp: int) -> int`
  - `progress(xp: int) -> tuple[int, int, int]` = (niveau, XP dans le niveau, coût du niveau suivant)
  - `message_counts(content: str, has_attachments: bool) -> bool`
  - `voice_xp(minute_index: int) -> int`
  - `eligible_listeners(states: Iterable[VoiceState-like]) -> int` (objets avec `.bot`, `.deaf`, `.self_deaf`)
  - `role_tier(level: int) -> int | None` (plus haut multiple de 10 ≤ niveau, `None` sous 10)
  - `season_rewards(old_level: int, new_level: int) -> list[tuple[int, int]]` = [(niveau, pièces)] pour chaque niveau franchi

- [ ] **Step 1: tests** :
  - `cost(1) == 200`, `cost(2) == 220`, `cost(3) == 242`, `cost(10) == 471`
  - `level_of(0) == 0`, `level_of(199) == 0`, `level_of(200) == 1`, `level_of(419) == 1`, `level_of(420) == 2`
  - `progress(300) == (1, 100, 220)`
  - `message_counts("ok", False) is False`, `message_counts("  salut  ", False) is True`, `message_counts("", True) is True`
  - `[voice_xp(m) for m in (0, 119, 120, 121, 122, 359, 360, 500)] == [1, 1, 1, 0, 1, 0, 0, 0]`
  - `eligible_listeners` : un bot + un membre en sourdine + deux membres normaux → `2`
  - `role_tier(9) is None`, `role_tier(10) == 10`, `role_tier(47) == 40`, `role_tier(130) == 100`
  - `season_rewards(4, 7) == [(5, 100), (6, 120), (7, 140)]`, `season_rewards(7, 7) == []`
  - `test_a_year_of_median_activity_reaches_about_level_34` : `level_of(140 * 365)` entre 33 et 35 (calage du design).
- [ ] **Step 2:** `uv run pytest tests/test_levels_rules.py -q` → échec (module absent).
- [ ] **Step 3:** implémenter `rules.py`.
- [ ] **Step 4:** tests verts, ruff propre.

---

### Task 3: tables et service SQL des niveaux

**Files:**
- Create: `bot/db/migrations/037_levels.sql`, `bot/cogs/levels/service.py`
- Test: `tests/test_levels_service.py`

**Interfaces:**
- Migration 037 (idempotente, `IF NOT EXISTS`) :
  - `seasons (id BIGSERIAL PK, guild_id BIGINT NOT NULL, number INT NOT NULL, started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), ended_at TIMESTAMPTZ, UNIQUE (guild_id, number))` + index unique partiel `ON seasons (guild_id) WHERE ended_at IS NULL` (une seule saison ouverte)
  - `xp_members (guild_id, user_id, season_xp BIGINT NOT NULL DEFAULT 0, global_xp BIGINT NOT NULL DEFAULT 0, last_message_xp_at TIMESTAMPTZ, PK (guild_id, user_id))`
  - `xp_voice_days (guild_id, user_id, day DATE, minutes INT NOT NULL DEFAULT 0, PK (guild_id, user_id, day))`
  - `season_results (guild_id, season INT, user_id, level INT, rank INT, xp BIGINT, PK (guild_id, season, user_id))`
  - `levels_config (guild_id PK, announce_channel_id BIGINT, excluded_channel_ids BIGINT[] NOT NULL DEFAULT '{}', role_ids JSONB NOT NULL DEFAULT '{}', private BOOLEAN NOT NULL DEFAULT FALSE)` — `role_ids` : `{"10": id, ...}`
- Produces (`bot.cogs.levels.service`) :
  - `@dataclass(frozen=True) class XpChange: user_id: int; old_season: int; new_season: int; old_global: int; new_global: int`
  - `active_season(guild_id: int) -> asyncpg.Record | None` (colonnes `id, number, started_at`)
  - `add_xp(conn, guild_id: int, user_id: int, amount: int) -> XpChange` — upsert + `RETURNING` des anciennes et nouvelles valeurs ; niveaux calculés par `rules.level_of`
  - `voice_minute(conn, guild_id: int, user_id: int, day: date) -> int` — incrémente et renvoie l'index de la minute **avant** incrément (0 pour la première)
  - `get_config(guild_id) -> asyncpg.Record | None`, `set_config(guild_id, **fields) -> None`
  - `top_season(guild_id, limit=5)`, `top_global(guild_id, limit=5)`, `rank_of(guild_id, user_id, column: Literal["season_xp", "global_xp"]) -> tuple[int, int] | None` = (rang, XP)
  - `member_xp(guild_id, user_id) -> tuple[int, int]` = (saison, global), `(0, 0)` si absent

- [ ] **Step 1: tests** (pool et connexion simulés) :
  - `test_add_xp_reports_levels_before_and_after` : `conn.fetchrow` renvoie `{"old_season": 180, "season_xp": 220, "old_global": 180, "global_xp": 220}` → `XpChange(…, 0, 1, 0, 1)`.
  - `test_voice_minute_returns_the_index_before_increment` : `conn.fetchval` renvoie `1` (valeur après) → `0`.
  - `test_rank_of_unknown_member_is_none`.
  - `test_migration_037_parses` : le fichier se parse avec `pglast` (dépendance de test déjà utilisée ailleurs, sinon `uv run --with pglast`).
- [ ] **Step 2:** tests en échec.
- [ ] **Step 3:** migration + service.
- [ ] **Step 4:** tests verts, ruff propre.

---

### Task 4: cog `levels` — gain d'XP, montées de niveau

**Files:**
- Create: `bot/cogs/levels/cog.py`, `bot/cogs/levels/cards.py`
- Modify: `bot/core/bot.py` (ajouter `"bot.cogs.levels.cog"` avant `"bot.cogs.setup.cog"`)
- Test: `tests/test_levels_cog.py`, `tests/test_levels_cards.py`

**Interfaces:**
- Consumes : Task 2 (`rules`), Task 3 (`service`), Task 1 (`bot.render`), `currency.service.adjust`.
- Produces :
  - `levels.cards.render_level_card(name: str, color: RGB, level: int, role_name: str | None, coins: int, avatar: bytes | None) -> bytes`
  - `LevelsCog.apply(guild: discord.Guild, change: XpChange) -> None` — paie, change le rôle, annonce. Utilisé aussi par `/xp-admin` (Task 6).
  - `already_paid(conn, reason: str) -> bool` dans `levels/service.py` : `SELECT 1 FROM currency_transactions WHERE reason = $1`.

Comportement :
- `on_message` : ignore bots, DM, autre guilde, salons exclus, absence de saison active, `message_counts` faux, et un membre crédité il y a moins de 60 s (mémoire **et** `last_message_xp_at`, pour survivre à un redémarrage). Sinon `add_xp(+20)` puis `apply`.
- Boucle `tasks.loop(minutes=1)` : pour chaque salon vocal hors AFK, si `eligible_listeners ≥ 2`, pour chaque membre éligible : `voice_minute` → `voice_xp(index)` → `add_xp` si > 0 → `apply`. Erreur sur un membre : journalisée, la boucle continue (gestionnaire `.error` qui relance, comme les autres tickers).
- `apply` : dans une transaction, pour chaque `(niveau, pièces)` de `season_rewards`, `adjust(... reason=f"level_reward:{saison}:{niveau}")` sauf si `already_paid`. Si `role_tier(new_global) != role_tier(old_global)` : ajoute le rôle du palier, retire les autres rôles de `role_ids` (`discord.Forbidden`/`HTTPException` journalisés). Annonce dans `announce_channel_id` (ou en MP si `private`) : palier de rôle → `render_level_card` ; sinon une ligne « **{nom}** passe niveau {n} (saison) · +{pièces} pièces ».

- [ ] **Step 1: tests** :
  - `test_short_message_gives_nothing`, `test_excluded_channel_gives_nothing`, `test_no_active_season_gives_nothing`
  - `test_second_message_within_a_minute_gives_nothing`
  - `test_voice_needs_two_listeners` : un seul membre éligible + un bot → aucun `add_xp`
  - `test_voice_minutes_survive_a_restart` : `voice_minute` renvoie 130 (index déjà en base) → `add_xp` reçoit `voice_xp(130)` = 1, puis avec 131 → aucun `add_xp`
  - `test_jumping_three_levels_pays_each_once` : `XpChange(old_season=4, new_season=7)` → trois `adjust` (100, 120, 140) ; relancé avec `already_paid` vrai → aucun
  - `test_role_tier_change_swaps_roles` : global 9 → 11 : `add_roles` du rôle « 10 », `remove_roles` des autres rôles configurés présents
  - `test_forbidden_role_does_not_stop_the_loop` : `add_roles` lève `discord.Forbidden` → pas d'exception, annonce quand même envoyée
  - `test_tier_announcement_is_an_image`, `test_plain_announcement_is_one_line`
  - `test_level_card_size` (`tests/test_levels_cards.py`) : PNG 1080×540, nom avec emoji ne lève pas
- [ ] **Step 2:** tests en échec.
- [ ] **Step 3:** implémenter `cards.py` puis `cog.py` ; enregistrer le cog.
- [ ] **Step 4:** `uv run pytest -q` vert, ruff propre.

---

### Task 5: `/setup niveaux` et aide

**Files:**
- Modify: `bot/cogs/setup/cog.py`, `bot/cogs/help/embeds.py`
- Test: `tests/test_levels_setup.py`, `tests/test_help.py` (un cas ajouté)

**Interfaces:**
- Consumes : `levels.service.set_config`, `rules.ROLE_TIERS`.
- `/setup niveaux salon:<TextChannel> [salons_exclus: str] [prive: bool]` — `salons_exclus` = mentions de salons séparées par des espaces (`<#id>`), lues par regex `<#(\d+)>`. Crée les rôles manquants « Niveau 10 » … « Niveau 100 » (sans permission, `hoist=False`, `mentionable=False`), réutilise ceux qui existent déjà par nom, enregistre leurs ids. Réponse en français listant les salons exclus et les rôles créés. Prévient si le rôle du bot n'est pas au-dessus des rôles créés.
- Aide : section « Niveaux » (`/profil`, `/setup niveaux` pour les modos), visible quand `levels_config` existe.

- [ ] **Step 1: tests** : `test_setup_creates_missing_tier_roles_only` (un rôle « Niveau 10 » existe déjà → 9 créations), `test_excluded_channels_are_parsed_from_mentions`, `test_help_lists_levels_once_configured`.
- [ ] **Step 2:** échec.
- [ ] **Step 3:** implémenter.
- [ ] **Step 4:** vert, ruff propre.

---

### Task 6: saisons — lancement, fin, administration

**Files:**
- Create: `bot/cogs/levels/seasons.py`
- Modify: `bot/cogs/levels/cog.py` (groupes `/saison-admin` et `/xp-admin`, `default_permissions(administrator=True)`), `bot/cogs/currency/service.py` (`STARTING_BALANCE = 0`), `tests/test_currency_service.py` (valeurs attendues)
- Test: `tests/test_levels_seasons.py`

**Interfaces:**
- Produces (`bot.cogs.levels.seasons`) :
  - `open_markets(guild_id) -> list[asyncpg.Record]` (statut `open` ou `locked`)
  - `launch(guild_id: int) -> LaunchResult` avec `LaunchResult = Literal["ok", "season_open", "markets_open"]` ; « ok » : une transaction qui écrit `season_reset:<n>` de `-solde` pour chaque portefeuille `user_id <> 0` de solde non nul, vide `xp_members` (saison **et** global au premier lancement seulement, c'est-à-dire s'il n'existe aucune saison passée), vide `xp_voice_days`, insère la saison `n`
  - `finish(guild_id: int) -> int | None` (numéro de la saison fermée) : fige `season_results` (niveau, rang par `season_xp`, XP), remet `season_xp` à 0 (global intact), remet les soldes à zéro comme `launch`, ferme la saison et ouvre `n + 1` ; refuse s'il y a des marchés ouverts (renvoie `None`)
- Commandes : `/saison-admin lancer` et `/saison-admin terminer` (bouton de confirmation éphémère, 60 s), `/saison-admin statut` ; `/xp-admin ajouter membre montant motif` et `/xp-admin retirer …` (XP saison et global, jamais sous 0 ; passe par `LevelsCog.apply` ; journalisé par `logger.info` avec l'auteur et le motif).
- Le badge « S<année> · niv. N » est lu depuis `season_results` (affiché au lot 2) ; la carte souvenir est hors lot 1.

- [ ] **Step 1: tests** :
  - `test_launch_refuses_open_markets` → `"markets_open"`, aucun `execute` d'écriture
  - `test_launch_twice_is_refused` → `"season_open"`
  - `test_reset_skips_the_house` : la requête de sélection des portefeuilles exclut `user_id = 0` (ou aucun `adjust` pour 0)
  - `test_reset_writes_a_ledger_line_per_wallet` : soldes 1 000 et 250 → `adjust(-1000, "season_reset:1")`, `adjust(-250, "season_reset:1")`
  - `test_finish_keeps_global_xp` : la requête de remise à zéro ne touche que `season_xp`
  - `test_new_wallet_starts_at_zero` (`currency`) : `STARTING_BALANCE == 0`
  - `test_xp_admin_never_goes_below_zero`
- [ ] **Step 2:** échec.
- [ ] **Step 3:** implémenter ; mettre à jour les tests `currency` qui supposaient 1 000.
- [ ] **Step 4:** `uv run pytest -q` vert, ruff propre.

---

### Task 7: gains LoLdle et anniversaire

**Files:**
- Create: `bot/cogs/loldle/rewards.py`
- Modify: `bot/cogs/loldle/cog.py` (`_on_event` sur `win` et `_on_connect` → `rewards.sweep`), `bot/cogs/birthday/cog.py` (`_send_birthday_wishes`)
- Test: `tests/test_loldle_rewards.py`, `tests/test_birthday.py` (cas ajouté)

**Interfaces:**
- Produces (`bot.cogs.loldle.rewards`) :
  - `reward(tries: int, streak_before: int) -> int` (streak = jours gagnés consécutifs **avant** ce jour, depuis le début de la saison)
  - `streak_before(days_won: Sequence[date], day: date) -> int`
  - `sweep(guild_id: int) -> list[tuple[int, int]]` — pour chaque ligne de `loldle_results` avec `day ≥ date de début de la saison active` (Paris) sans écriture `loldle_win:<jour>` pour ce membre : `adjust` dans une transaction par membre ; renvoie `[(user_id, pièces)]`. Aucune saison active → `[]`.
- Anniversaire : après l'annonce, pour chaque membre fêté, `grant(guild_id, user_id, 500, f"birthday:{année}")` sauf si cette raison existe déjà pour lui ; la phrase d'annonce ajoute « +500 pièces ».

- [ ] **Step 1: tests** :
  - `reward(3, 0) == 150`, `reward(6, 0) == 100`, `reward(7, 0) == 50`, `reward(4, 5) == 150`, `reward(2, 30) == 250`
  - `streak_before([d1, d2, d3], d4) == 3` (jours consécutifs), `== 0` si `d3` manque
  - `test_sweep_pays_each_win_once` : un second appel ne paie rien (raison déjà au grand livre)
  - `test_wins_before_the_season_are_not_paid`
  - `test_birthday_pays_once_per_year`
- [ ] **Step 2:** échec.
- [ ] **Step 3:** implémenter, brancher dans les deux cogs (marquer le classement des pièces « dirty » après un paiement, comme le fait déjà le LoLdle).
- [ ] **Step 4:** vert, ruff propre.

---

### Task 8: `/profil`

**Files:**
- Create: `bot/cogs/profile/__init__.py`, `bot/cogs/profile/card.py`, `bot/cogs/profile/cog.py`
- Modify: `bot/core/bot.py`, `bot/cogs/help/embeds.py`
- Test: `tests/test_profile_card.py`, `tests/test_profile_cog.py`

**Interfaces:**
- Consumes : `bot.render`, `levels.service.member_xp/rank_of`, `levels.rules.progress/role_tier`, `customs` (`LolAmisClient.list_persons`, table `custom_games`).
- Produces :
  - `@dataclass(frozen=True) class ProfileData: name: str; color: RGB; global_level: int; role_name: str | None; season_number: int; season_level: int; season_rank: int | None; season_xp_in_level: int; season_xp_needed: int; lol_rank: str | None; lol_lane: str | None`
  - `card.render_profile(data: ProfileData, avatar: bytes | None) -> bytes` (1080×1350, fond dégradé par défaut ; cadre, fond et badges arrivent au lot 2)
  - `favourite_lane(teams_rows: Iterable[dict], person_id: int) -> str | None` : poste le plus joué (`LANES` de `customs/embeds.py`, indices 0–4), `None` si jamais joué
- `/profil [membre]` : réponse publique avec l'image. Couleur du pseudo = `member.color` (gris clair si `Color.default()`). Section LoL seulement si le customs est configuré et que le membre est lié à lol-amis (liste des personnes mise en cache 1 h ; erreur lol-amis → section absente, jamais d'erreur visible). Aucune saison active → réponse éphémère « Les niveaux démarrent avec la grande mise à jour. »

- [ ] **Step 1: tests** :
  - `test_profile_card_size` : PNG 1080×1350
  - `test_profile_without_lol_section_still_renders`
  - `test_profile_never_shows_raw_counters` : `ProfileData` n'a aucun champ messages/vocal/musique (assertion sur `dataclasses.fields`)
  - `test_favourite_lane` : trois parties Mid, une Top → `"Mid"`
  - `test_lolamis_down_hides_the_section`
- [ ] **Step 2:** échec.
- [ ] **Step 3:** implémenter, enregistrer le cog, entrée d'aide.
- [ ] **Step 4:** vert, ruff propre.

---

### Task 9: `#classements` en images

**Files:**
- Create: `bot/db/migrations/038_rankings.sql`, `bot/cogs/rankings/__init__.py`, `bot/cogs/rankings/podium.py`, `bot/cogs/rankings/cog.py`
- Modify: `bot/cogs/setup/cog.py` (`/setup classements`), `bot/core/bot.py`, `bot/cogs/help/embeds.py`
- Test: `tests/test_rankings.py`

**Interfaces:**
- Migration 038 : `rankings_config (guild_id PK, channel_id BIGINT NOT NULL, xp_message_id BIGINT, voice_message_id BIGINT, text_message_id BIGINT)`.
- Produces :
  - `@dataclass(frozen=True) class PodiumEntry: name: str; color: RGB; value: str; avatar: bytes | None`
  - `podium.render_podium(kicker: str, title: str, entries: list[PodiumEntry], footer: str) -> bytes` (top 5 : podium pour 1 à 3, lignes pour 4 et 5 ; moins de 5 entrées → places vides absentes, 0 entrée → « Personne pour l'instant »)
  - `RankingsCog` : `tasks.loop(hours=1)` qui édite les trois messages (podium XP de saison, podium vocal sur 7 jours glissants depuis `voice_sessions` en excluant le salon AFK, texte top 10 global + top 10 floshcoins hors banque) ; message disparu → recréé et id réenregistré.
  - Vue persistante `custom_id="rankings:me"` : « Ma position » → éphémère « Tu es {rang}e en saison ({xp} XP){, à {écart} XP de {nom}} ».
- `/setup classements salon:<TextChannel>` : publie les trois messages, enregistre la config, et **supprime** les lignes `voice_leaderboard` et `currency_leaderboard` de la guilde (les anciens classements cessent d'être mis à jour ; leurs messages restent, la réponse invite à les supprimer).

- [ ] **Step 1: tests** :
  - `test_podium_with_two_entries_renders`, `test_empty_podium_says_so`
  - `test_voice_week_excludes_afk_channel` (la requête reçoit l'id du salon AFK)
  - `test_coins_board_skips_the_house`
  - `test_my_position_when_unranked` → « Tu n'as pas encore d'XP cette saison. »
  - `test_setup_rankings_retires_old_boards`
  - `test_deleted_message_is_recreated`
- [ ] **Step 2:** échec.
- [ ] **Step 3:** implémenter.
- [ ] **Step 4:** `uv run pytest -q` vert, ruff propre.

---

### Task 10: scénario de test et docs

**Files:**
- Modify: `docs/grande-maj/test-serveur.md` (section « Lot 1 »), `docs/grande-maj/README.md` (statut du lot 1)

- [ ] **Step 1:** ajouter au guide un scénario : `/setup niveaux`, `/setup classements`, `/saison-admin lancer` (avec un pari ouvert → refus, puis sans), messages et vocal à deux comptes, `/xp-admin ajouter` de 5 000 XP (montée de plusieurs niveaux, rôle « Niveau 10 », carte), victoire LoLdle (pièces), anniversaire du jour, `/profil`, « Ma position », redémarrage du bot en plein vocal.
- [ ] **Step 2:** `uv run pytest -q` et `uv run ruff check bot tests` une dernière fois.
