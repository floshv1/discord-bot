# Lot 2 (boutique) — catalogue, cabine d'essayage, consommables, dons, collection, succès : plan d'implémentation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** livrer la boutique de la grande MAJ : des objets surtout visuels qui s'essaient avant
l'achat (**cabine d'essayage**), des consommables, les dons, la collection LoLdle et les succès.
Avec le lot 1, c'est ce qui manque pour lancer la grande MAJ.

**Architecture:** un cog `shop` : catalogue pur dans le code (`catalog.py`), styles de profil purs
(`style.py`), service SQL (`service.py`), vues Discord en composants v2 (`views.py`), cog
(`cog.py`). Un cog `achievements` (catalogue pur, évaluation SQL, paiement idempotent). La
collection LoLdle vit dans `bot/cogs/loldle/collection.py`. La carte `/profil` du lot 1 reçoit un
`ProfileStyle` : c'est ce même rendu qui sert au profil, à la cabine et aux podiums.
Comme le lot 1, tout est inactif tant qu'aucune saison n'est ouverte.

**Tech Stack:** Python 3.13, discord.py 2.7.1 (`discord.ui.LayoutView`, `Container`, `Section`,
`ActionRow`, `Select`, `Modal`), asyncpg, Pillow, pytest (+ pytest-asyncio, `AsyncMock`), ruff.

**Spec:** `docs/grande-maj/02-economie-niveaux-design.md` (§ 4, 5, 6, 7 et 9 ; lot 2 du § 10),
listes arrêtées dans **§ 11** du même document.

## Global Constraints

- Textes aux membres **en français**, tutoiement ; commentaires de code en anglais.
- **Pas de commit par l'exécutant** : « Commit » = suite verte + ruff propre. Le propriétaire commite.
- Branche `feat/boutique-lot2`, partant de `feat/niveaux-lot1` (ou de `main` une fois le lot 1 mergé).
  Migrations numérotées à partir de **039**.
- Toute écriture de pièces passe par `currency_service.adjust(conn, …)` **dans une transaction** qui
  verrouille le portefeuille d'abord. Raisons de grand livre :
  `shop:<clé>` (achat), `shop_gift:<clé>:<destinataire>` (objet offert), `gift_out:<destinataire>`,
  `gift_in:<donateur>`, `gift_tax`, `achievement:<clé>`, `shop_refund:<clé>`.
- **Rien n'est débité si rien n'est livré** : achat et livraison (ligne d'inventaire, rôle de couleur)
  dans la même transaction ; un rôle impossible à donner annule la transaction.
- Achats, inventaire, style équipé, succès et collection **survivent aux saisons**
  (`seasons.launch/finish` ne touchent à aucune table de ce lot).
- La banque (`HOUSE_USER_ID = 0`) ne peut ni acheter, ni donner, ni recevoir de don ; elle reçoit la taxe.
- Hors saison ouverte : `/boutique`, `/donner` et les succès répondent « La boutique ouvre avec la
  grande mise à jour. » (même garde que `/profil`).
- Toute publication : `allowed_mentions=AllowedMentions.none()`. Tout texte dessiné passe par `render.clean_text`.
- Anti-spoil inchangé : aucun compteur brut sur les images ; les succès disent « 10 h de vocal »
  comme **objectif atteint**, jamais un total courant.
- Rendus Pillow via `asyncio.to_thread`. Cabine : au plus **un rendu toutes les 3 s** par membre.

## Review Focus

1. Double clic sur « Acheter le tout », ou deux achats concurrents : un seul débit, pas de doublon
   d'inventaire, jamais de solde négatif. → Task 3, `test_concurrent_checkout_debits_once`,
   `test_checkout_refuses_when_one_item_is_already_owned`.
2. Rôle de couleur refusé par Discord (hiérarchie) : rien n'est débité. → Task 4,
   `test_color_role_failure_rolls_back_the_purchase`.
3. Succès vérifié deux fois en même temps (événement + balayage de nuit) : payé une fois. → Task 9,
   `test_unlock_pays_once_under_race`.
4. Gel de série : consommé une seule fois par jour manqué, jamais un jour gagné, jamais plus de 3 en
   réserve. → Task 6, `test_freeze_used_once_for_a_missed_day`, `test_freeze_reserve_is_capped`.
5. `/donner` : taxe juste, plafond journalier, pas de don à soi, à un bot ou à la banque. → Task 7.

---

## Fichiers

| Fichier | Rôle |
|---|---|
| `bot/cogs/shop/catalog.py` | catalogue pur : objets, catégories, prix, types, couleurs, cadres, fonds, titres, accents |
| `bot/cogs/shop/style.py` | `ProfileStyle` (ce qui est équipé) + résolution clé → couleurs/dégradé |
| `bot/render/core.py` | + `styled_frame`, `title_ribbon`, `badge_row` |
| `bot/cogs/profile/card.py` | `render_profile(data, avatar, style, splash=None, badges=())` |
| `bot/db/migrations/039_shop.sql` | inventaire, style équipé, config boutique, gels de série, collection, succès, compteurs |
| `bot/cogs/shop/service.py` | inventaire, panier (achat atomique), équipement, dons |
| `bot/cogs/shop/roles.py` | rôles de couleur : création (`/setup boutique`), attribution exclusive |
| `bot/cogs/shop/views.py` | `/boutique` (catalogue paginé), cabine d'essayage, « Mes objets » |
| `bot/cogs/shop/cog.py` | `/boutique`, `/profil modifier`, `/donner`, `/boutique-admin` |
| `bot/cogs/loldle/collection.py` | collection de champions + cache disque des splash |
| `bot/cogs/loldle/rules.py`, `service.py`, `rewards.py` | prix des indices, jours gelés comptés dans les séries |
| `bot/cogs/achievements/{catalog,service,cog}.py` | succès : catalogue, évaluation, paiement, balayage |
| `bot/cogs/levels/cog.py` | + compteur de minutes de messages, crochet succès |
| `bot/cogs/setup/cog.py`, `bot/core/bot.py`, `bot/cogs/help/embeds.py` | `/setup boutique`, cogs, aide |

---

### Task 1: catalogue pur

**Files:**
- Create: `bot/cogs/shop/__init__.py`, `bot/cogs/shop/catalog.py`
- Test: `tests/test_shop_catalog.py`

**Interfaces:**
- Produces (`bot.cogs.shop.catalog`) :
  - `Category = Literal["couleur", "titre", "cadre", "fond", "accent", "badge", "conso"]`
  - `Kind = Literal["permanent", "consumable"]`
  - `@dataclass(frozen=True) class Item: key: str; name: str; category: Category; price: int; kind: Kind = "permanent"; max_stack: int = 1; description: str = ""; grants: tuple[str, ...] = ()`
  - `ITEMS: tuple[Item, ...]` ; `BY_KEY: dict[str, Item]` ; `in_category(cat) -> list[Item]`
  - Valeurs, toutes de **§ 11 du design** :
    - `color:<slug>` × 8 (2 000) ; `color_premium:<slug>` × 4 (6 000, `grants` = les 8 de base) ;
      une couleur de base achetée donne **les 8** (`grants`) : on change ensuite gratuitement
    - `title:<slug>` × 12 (1 000)
    - `frame:<slug>` × 6 (3 000)
    - `bg:<slug>` × 8 (1 500)
    - `accent` (800, débloque la palette `ACCENTS` de 8 couleurs)
    - `badge_slot:4` (1 500), `badge_slot:5` (3 000, exige `badge_slot:4`)
    - `streak_freeze` (800, `consumable`, `max_stack=3`)
  - `COLORS`, `PREMIUM_COLORS`, `ACCENTS: dict[str, tuple[str, RGB]]` (slug → nom, couleur)
  - `FRAMES: dict[str, FrameStyle]` avec `@dataclass(frozen=True) class FrameStyle: name: str; colors: tuple[RGB, ...]; glow: bool`
  - `BACKGROUNDS: dict[str, tuple[str, RGB, RGB]]` (slug → nom, haut, bas)
  - `TITLES: dict[str, str]` (slug → texte affiché)
  - `requires(item) -> str | None` (`badge_slot:5` → `badge_slot:4`)

- [ ] **Step 1: tests** :
  - `test_every_key_is_unique_and_prefixed_by_its_category`
  - `test_prices_match_the_design` (couleur 2 000, premium 6 000, titre 1 000, cadre 3 000, fond 1 500, accent 800, emplacements 1 500/3 000, gel 800)
  - `test_eight_base_colors_four_premium_none_is_gold` : aucune couleur à moins de 40 de distance RVB de `(232, 185, 49)` (réservée à l'« Or du serveur », lot 3)
  - `test_colors_are_readable_on_discord_dark_theme` : contraste WCAG ≥ 3:1 contre `#313338` (fond du thème sombre) pour les 12 couleurs. Le thème clair n'est pas exigé : les teintes pastel y tombent sous 2:1, c'est accepté (§ 11 du design)
  - `test_premium_grants_the_base_colors`
  - `test_badge_slot_5_requires_slot_4`
- [ ] **Step 2:** `uv run pytest tests/test_shop_catalog.py -q` → échec (module absent).
- [ ] **Step 3:** implémenter.
- [ ] **Step 4:** vert, ruff propre.

---

### Task 2: style de profil et rendu

**Files:**
- Create: `bot/cogs/shop/style.py`
- Modify: `bot/render/core.py`, `bot/render/__init__.py`, `bot/cogs/profile/card.py`, `bot/cogs/rankings/podium.py`
- Test: `tests/test_shop_style.py`, `tests/test_profile.py` (ajouts), `tests/test_render.py` (ajouts)

**Interfaces:**
- Produces (`bot.cogs.shop.style`) :
  - `@dataclass(frozen=True) class ProfileStyle: background: str | None = None; frame: str | None = None; title: str | None = None; color: str | None = None; accent: str | None = None; badges: tuple[str, ...] = ()` — `background` vaut `bg:<slug>` ou `splash:<champion_id>`
  - `DEFAULT = ProfileStyle()`
  - `resolve(style) -> Resolved` avec `Resolved(top: RGB, bottom: RGB, splash_champion: str | None, frame: FrameStyle | None, title: str | None, name_color: RGB | None, accent: RGB)` — clé inconnue (objet retiré du catalogue) → valeur par défaut, jamais d'erreur
- Produces (`bot.render`) :
  - `styled_frame(avatar_disc_img, style: FrameStyle) -> Image` : anneau en dégradé conique des `colors`, halo flou si `glow`
  - `title_ribbon(img, center_x, y, text, accent) -> None`
  - `badge_row(img, center_x, y, labels: Sequence[str], accent) -> None` (3 à 5 pastilles, texte seulement : la police n'a pas d'emoji)
- Modify : `render_profile(data, avatar, style: Resolved = DEFAULT_RESOLVED, splash: bytes | None = None, badges: Sequence[str] = ()) -> bytes` ; la couleur du pseudo reste celle du rôle Discord **sauf** en cabine, où `style.name_color` la remplace (aperçu d'une couleur pas encore achetée).
- Les podiums (`render_podium`) dessinent cadre et titre de chaque entrée : `PodiumEntry` gagne `frame: FrameStyle | None = None, title: str | None = None`.

- [ ] **Step 1: tests** :
  - `test_unknown_keys_fall_back_to_defaults` (`bg:supprime`, `frame:xx`)
  - `test_profile_renders_with_every_frame_and_background` (paramétré sur le catalogue, taille 1080×1350)
  - `test_profile_renders_with_a_splash_background` et avec `splash=b"cassé"`
  - `test_title_is_drawn_under_the_name` (pixel non uniforme dans la bande du titre quand `title` est donné, uniforme sinon)
  - `test_five_badges_fit` (aucune pastille ne dépasse `WIDTH - 80`)
  - `test_podium_entry_with_frame_and_title_renders`
- [ ] **Step 2:** échec.
- [ ] **Step 3:** implémenter ; le `/profil` du lot 1 passe le style équipé (Task 3) dès qu'il existe.
- [ ] **Step 4:** vert, ruff propre. Générer les 6 cadres et 8 fonds dans un dossier temporaire et les
  regarder (`PYTHONPATH=. uv run python -c …`) avant de valider.

---

### Task 3: tables, inventaire et panier

**Files:**
- Create: `bot/db/migrations/039_shop.sql`, `bot/cogs/shop/service.py`
- Test: `tests/test_shop_service.py`

**Interfaces:**
- Migration 039 (idempotente) :
  - `shop_inventory (guild_id, user_id, item_key TEXT, quantity INT NOT NULL DEFAULT 1 CHECK (quantity >= 0), acquired_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), gifted_by BIGINT, PRIMARY KEY (guild_id, user_id, item_key))`
  - `profile_style (guild_id, user_id, background TEXT, frame TEXT, title TEXT, color TEXT, accent TEXT, badges TEXT[] NOT NULL DEFAULT '{}', PRIMARY KEY (guild_id, user_id))`
  - `shop_config (guild_id PK, color_role_ids JSONB NOT NULL DEFAULT '{}')` (slug → id de rôle)
  - `loldle_freezes (guild_id, user_id, day DATE, PRIMARY KEY (guild_id, user_id, day))`
  - `loldle_collection (guild_id, user_id, champion_id TEXT, first_day DATE NOT NULL, gold BOOLEAN NOT NULL DEFAULT FALSE, PRIMARY KEY (guild_id, user_id, champion_id))`
  - `achievements (guild_id, user_id, key TEXT, unlocked_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), PRIMARY KEY (guild_id, user_id, key))`
  - `ALTER TABLE xp_members ADD COLUMN IF NOT EXISTS message_minutes BIGINT NOT NULL DEFAULT 0` (jamais remis à zéro, sert aux succès)
- Produces (`bot.cogs.shop.service`) :
  - `owned(guild_id, user_id) -> dict[str, int]` (clé → quantité, en incluant les `grants`)
  - `get_style(guild_id, user_id) -> ProfileStyle` ; `set_style(guild_id, user_id, style) -> None` — refuse (`ValueError`) toute clé non possédée (sauf `splash:<id>` présent dans la collection)
  - `@dataclass class CheckoutResult: ok: bool; total: int; balance: int; reason: Literal["ok", "funds", "owned", "requires", "stack", "closed"] ; items: list[str]`
  - `checkout(guild_id, user_id, keys: list[str], *, recipient_id: int | None = None) -> CheckoutResult` — une transaction : verrouille le portefeuille, vérifie chaque objet (déjà possédé, prérequis, pile pleine), le solde du total, débite **une ligne de grand livre par objet**, insère l'inventaire. Avec `recipient_id` : l'objet va chez le destinataire, raison `shop_gift:<clé>:<id>`.
  - `consume(conn, guild_id, user_id, key) -> bool` (décrémente si > 0)
- [ ] **Step 1: tests** (pool simulé, comme `tests/test_currency_service.py`) :
  - `test_checkout_debits_the_total_and_one_ledger_line_per_item`
  - `test_checkout_refuses_when_one_item_is_already_owned` (rien débité)
  - `test_checkout_refuses_without_funds` (rien débité, `reason="funds"`)
  - `test_concurrent_checkout_debits_once` (deux `checkout` du même objet en `asyncio.gather` sur un faux verrou : un `ok`, un `owned`)
  - `test_buying_a_base_color_grants_all_eight`
  - `test_set_style_refuses_an_item_not_owned`
  - `test_gift_lands_in_the_recipient_inventory`
  - `test_house_cannot_buy_or_receive`
  - `test_migration_039_parses`
- [ ] **Step 2:** échec. **Step 3:** implémenter. **Step 4:** vert, ruff propre.

---

### Task 4: rôles de couleur

**Files:**
- Create: `bot/cogs/shop/roles.py`
- Modify: `bot/cogs/setup/cog.py` (`/setup boutique`)
- Test: `tests/test_shop_roles.py`

**Interfaces:**
- `/setup boutique` : crée les 12 rôles « Couleur · <nom> » (aucune permission, non mentionnables),
  **juste sous le rôle du bot** et donc au-dessus des rôles de niveau ; enregistre `color_role_ids`.
  Relancé : réutilise les rôles existants, recrée ceux supprimés, réordonne.
- `apply_color(member, slug | None, role_ids) -> None` : retire tous les autres rôles de couleur, ajoute
  le bon (un seul rôle de couleur à la fois). Lève `ColorRoleError` si Discord refuse.
- L'équipement d'une couleur (cabine « Appliquer » ou achat) appelle `apply_color` **dans** la
  transaction d'achat ; une `ColorRoleError` annule tout (rien débité) et le membre lit
  « Je n'arrive pas à te donner ce rôle, préviens un admin. Tu n'as rien payé. »
- [ ] **Step 1: tests** :
  - `test_setup_creates_twelve_roles_below_the_bot`
  - `test_setup_twice_reuses_roles`
  - `test_apply_color_keeps_a_single_color_role`
  - `test_color_role_failure_rolls_back_the_purchase`
- [ ] **Step 2–4:** échec → implémenter → vert.

---

### Task 5: `/boutique`, cabine d'essayage, `/profil modifier`

**Files:**
- Create: `bot/cogs/shop/views.py`, `bot/cogs/shop/cog.py`
- Modify: `bot/core/bot.py`, `bot/cogs/help/embeds.py`, `bot/cogs/profile/cog.py` (style équipé, badges)
- Test: `tests/test_shop_views.py`

**Interfaces:**
- `/boutique` (éphémère, `LayoutView`) : en-tête avec le solde ; menu de catégorie ; **5 objets par
  page** (une `Section` par objet : nom, description, bouton prix à droite, grisé si trop cher ou
  possédé, « Possédé » sinon) ; Précédent / Suivant ; boutons **🪞 Cabine d'essayage** et **Mes objets**.
  Cliquer un prix d'objet visuel ouvre la cabine avec cet objet présélectionné ; un consommable
  s'achète directement après une confirmation.
- **Cabine d'essayage** (`FittingRoomView`, éphémère) :
  - 5 menus : **Fond** (8 dégradés + 16 splash les plus récents de la collection + « Autre champion… »
    qui ouvre un `Modal` de recherche par nom), **Cadre**, **Titre**, **Couleur** (base + premium),
    **Accent** ; chaque option est suffixée « · possédé » ou « · 1 500 🪙 » ; option « Aucun ».
  - Choisir ne débite rien : l'état vit dans la vue (`ProfileStyle` d'essai).
  - **Voir le résultat** : rend la carte `/profil` du membre (vraies données, vrai avatar, badges
    équipés) avec le style d'essai, et l'affiche dans le message avec un récapitulatif :
    « Cadre Néon 3 000 · Titre Stratège 1 000 · déjà possédé : fond Océan · Total 4 000 🪙 (solde 5 200) ».
  - **Acheter le tout et appliquer** : `checkout` des objets non possédés puis `set_style` ; grisé si
    rien à acheter ou solde insuffisant (« Il te manque 800 🪙 »).
  - **Appliquer** : seulement quand tout le choix est possédé.
  - **Offrir…** : sélecteur de membre, puis `checkout(..., recipient_id=…)` des objets non possédés
    **par le destinataire** ; rien n'est appliqué chez lui ; message privé « <nom> t'a offert … ».
  - Limite : un rendu toutes les 3 s par membre (« Doucement, réessaie dans 2 s. ») ; la vue expire
    après 14 min.
- `/profil modifier` : la même cabine, réduite aux objets possédés + splash de la collection + badges
  (menu multiple, autant de choix que d'emplacements : 3, 4 ou 5).
- `/profil` (lot 1) lit `get_style` et les badges ; affiche cadre, fond, titre, accent, badges.
- [ ] **Step 1: tests** (interactions simulées comme `tests/test_wrapped_cog.py`) :
  - `test_shop_closed_without_a_season`
  - `test_page_shows_five_items_and_greys_what_is_unaffordable`
  - `test_trying_items_debits_nothing`
  - `test_summary_lists_owned_and_to_buy_with_total`
  - `test_buy_all_calls_checkout_with_only_missing_items_then_applies`
  - `test_apply_is_disabled_until_everything_is_owned`
  - `test_render_is_rate_limited`
  - `test_gift_skips_items_the_recipient_already_has`
  - `test_edit_profile_offers_only_owned_items`
- [ ] **Step 2–4:** échec → implémenter → vert. Essayer la vue sur le serveur de test (Task 10).

---

### Task 6: consommables LoLdle (indices, gel de série)

**Files:**
- Modify: `bot/cogs/loldle/rules.py` (`HINTS`), `bot/cogs/loldle/service.py` (`solved_days`, `solved_by_user`), `bot/cogs/loldle/rewards.py`, `bot/cogs/loldle/cog.py` (tâche de minuit)
- Test: `tests/test_loldle_freeze.py`, `tests/test_loldle_rules.py` (prix)

**Interfaces:**
- `HINTS = {"spell": 100, "splash": 150, "letter": 200}` (design : indices à 100 minimum).
- Gel : à la clôture d'un jour (tâche existante de recap, après minuit Paris), pour chaque membre
  qui avait une série ≥ 1 la veille, n'a pas gagné ce jour-là et possède `streak_freeze` :
  `consume` + `INSERT loldle_freezes (day)` dans une transaction ; message privé « Ton gel a sauvé ta
  série de 12 jours. Il t'en reste 1. »
- Un jour gelé **compte comme gagné pour les séries** (`solved_days`/`solved_by_user` font l'union
  avec `loldle_freezes`, et `rewards.sweep` aussi pour le bonus de série), mais **ne rapporte rien**
  et n'entre pas dans la collection ni dans le classement LoLdle.
- [ ] **Step 1: tests** :
  - `test_hint_prices`
  - `test_freeze_used_once_for_a_missed_day`
  - `test_freeze_not_used_on_a_won_day_or_without_a_streak`
  - `test_frozen_day_keeps_the_streak_but_pays_nothing`
  - `test_freeze_reserve_is_capped` (achat d'un 4e → `reason="stack"`)
- [ ] **Step 2–4:** échec → implémenter → vert.

---

### Task 7: `/donner`

**Files:**
- Modify: `bot/cogs/shop/service.py`, `bot/cogs/shop/cog.py`
- Test: `tests/test_shop_gifts.py`

**Interfaces:**
- `GIFT_MIN = 100`, `GIFT_DAILY_MAX = 5_000`, `GIFT_TAX = 0.05`
- `give(guild_id, from_id, to_id, amount) -> GiftResult` : une transaction ; verrouille les deux
  portefeuilles **dans l'ordre des ids** (pas d'interblocage) ; taxe = `ceil(amount × 0,05)` à la
  charge du donateur (il paie `amount + taxe`, le destinataire reçoit `amount`) ; plafond calculé sur
  la somme des `gift_out:%` du jour Paris.
- `/donner membre: montant:` (public, sans ping) : « Flosh a donné 500 🪙 à Mika (taxe 25 🪙). »
- [ ] **Step 1: tests** : `test_tax_is_paid_by_the_giver`, `test_minimum_and_daily_cap`,
  `test_cannot_give_to_self_bot_or_house`, `test_wallets_locked_in_id_order`, `test_not_enough_coins`.
- [ ] **Step 2–4:** échec → implémenter → vert.

---

### Task 8: collection LoLdle

**Files:**
- Create: `bot/cogs/loldle/collection.py`
- Modify: `bot/cogs/loldle/cog.py` (à la victoire), `bot/cogs/profile/cog.py` (bouton Collection)
- Test: `tests/test_loldle_collection.py`

**Interfaces:**
- `record_win(guild_id, user_id, champion_id, day, tries)` : `INSERT … ON CONFLICT DO UPDATE SET gold = loldle_collection.gold OR EXCLUDED.gold` (`gold` = `tries <= 3`) ; seulement pour les victoires **depuis le lancement** (`solved_at >= saison 1.started_at`) ; rattrapage au démarrage par la même requête.
- `collection(guild_id, user_id) -> list[Entry]`, `count(guild_id, user_id) -> int`
- `splash(champion_id, session) -> bytes | None` : télécharge le splash Data Dragon une fois, le garde
  dans `data/splash/<id>.jpg` (volume persistant ; le dossier est créé au besoin), 5 s de délai max ;
  échec → `None` (le fond retombe sur le dégradé).
- Bouton **Collection** du `/profil` : éphémère, « 47 / 170 champions · 12 en or » + liste paginée.
- [ ] **Step 1: tests** : `test_win_adds_the_champion_once`, `test_gold_is_kept_once_earned`,
  `test_wins_before_launch_are_ignored`, `test_splash_cache_hits_disk_second_time`,
  `test_splash_download_failure_returns_none`.
- [ ] **Step 2–4:** échec → implémenter → vert. Vérifier que `data/` est un volume dans `compose.yml`
  (sinon l'ajouter et le noter pour le propriétaire).

---

### Task 9: succès

**Files:**
- Create: `bot/cogs/achievements/__init__.py`, `catalog.py`, `service.py`, `cog.py`
- Modify: `bot/cogs/levels/cog.py` (`message_minutes += 1` quand un message rapporte de l'XP ; crochet après XP), `bot/cogs/loldle/cog.py`, `bot/cogs/betting/service.py` (après règlement), `bot/cogs/customs/…` (après une partie `done`), `bot/cogs/shop/service.py` (après achat/don), `bot/cogs/rankings/cog.py` (podium du lundi)
- Test: `tests/test_achievements.py`

**Interfaces:**
- `@dataclass(frozen=True) class Achievement: key: str; name: str; description: str; coins: int; hidden: bool; metric: str; threshold: float`
- `ACHIEVEMENTS` = la liste du **design § 5** (24 succès), clés stables (`premiers_mots`, `bavard`, …).
- `metrics(guild_id, user_ids: list[int] | None) -> dict[int, dict[str, float]]` : une passe SQL,
  **depuis le début de la saison 1** :
  `message_minutes` (xp_members), `voice_hours` (`voice_sessions`, sessions plafonnées à 12 h comme
  le Wrapped), `voice_days` (jours distincts dans `voice_sessions`), `loldle_first_try`,
  `loldle_best_streak` (jours gelés inclus), `collection`, `customs_played`, `customs_organised`,
  `bet_odds_4` (un pari avec `payout >= 4 × amount`), `bets_won`, `podium_weeks`, `gifted_total`
  (`gift_out:%`), `purchases`, `global_level`, `night_message` (un message entre 3 h et 5 h Paris,
  depuis `audit_logs`).
- `unlockable(metrics) -> list[str]` (pur).
- `unlock(guild_id, user_id, keys) -> list[Achievement]` : une transaction par succès —
  `INSERT … ON CONFLICT DO NOTHING RETURNING` puis `adjust(+coins, "achievement:<clé>")` seulement
  si la ligne vient d'être insérée.
- Vérification : `check(guild_id, user_id)` après les événements listés (sans bloquer l'événement :
  `asyncio.create_task` + journalisation des erreurs) ; **balayage de nuit** à 4 h pour tout le monde.
- Annonce : message privé « 🏆 Succès débloqué : Bavard (+500 🪙) » ; repli sur rien si MP fermés.
- `podium_weeks` : le lundi à 0 h, le cog `rankings` note le top 3 vocal des 7 derniers jours dans
  `achievements_podium (guild_id, week DATE, user_id)` (ajouté à la migration 039).
- Bouton **Succès** du `/profil` : « 9 / 24 débloqués », les cachés en « ??? » tant que verrouillés.
  Les badges affichables = succès débloqués + badge souvenir de saison (`season_results`).
- [ ] **Step 1: tests** : `test_unlockable_thresholds` (paramétré sur les 24), `test_unlock_pays_once_under_race`,
  `test_hidden_achievements_show_question_marks`, `test_metrics_ignore_activity_before_launch`,
  `test_voice_sessions_are_capped_at_twelve_hours`, `test_event_hook_never_breaks_the_event`.
- [ ] **Step 2–4:** échec → implémenter → vert.

---

### Task 10: administration, aide, scénario de test

**Files:**
- Modify: `bot/cogs/shop/cog.py` (`/boutique-admin`), `bot/cogs/help/embeds.py`, `docs/grande-maj/test-serveur.md` (§ Lot 2), `docs/grande-maj/AVANCEMENT.md`, `docs/cogs.md`
- Test: `tests/test_shop_admin.py`

**Interfaces:**
- `/boutique-admin inventaire membre:` · `donner-objet membre: objet:` (sans débit, raison `admin`) ·
  `retirer-objet membre: objet:` · `rembourser membre: objet:` (retire l'objet et recrédite son prix,
  `shop_refund:<clé>`). Même permission que les autres commandes admin. Journalisé dans les logs.
- [ ] **Step 1: tests** : `test_refund_removes_and_credits`, `test_admin_gift_debits_nobody`.
- [ ] **Step 2:** scénario dans `test-serveur.md` : `/setup boutique` ; claim jusqu'à 10 000 🪙 via
  `/xp-admin`/`/currency give` ; cabine (essayer 3 objets, voir le résultat, acheter le tout, couleur
  visible sur le pseudo) ; double clic sur Acheter ; offrir un cadre ; `/profil modifier` ; gel de
  série (sauter un jour avec l'horloge du serveur de test) ; `/donner` au-delà du plafond ;
  débloquer « Premier achat » ; redémarrage du bot pendant une cabine ouverte (vue expirée proprement).
- [ ] **Step 3:** `uv run pytest -q` et `uv run ruff check . && uv run ruff format --check .` une dernière fois.
