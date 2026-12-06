# Lot 3b — demandes validées par un modo : plan d'implémentation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal :** titre perso, rôle perso et mise en avant s'achètent depuis `/boutique` par un formulaire ; un modo
accepte ou refuse dans le salon staff ; refus et silence (48 h) remboursent.

**Architecture :** un service `bot/cogs/shop/requests.py` (validation pure + opérations en transaction, SQL
isolé dans des fonctions remplaçables par des faux, comme `service.py`) ; une couche Discord
`bot/cogs/shop/requests_ui.py` (formulaires, carte staff, boutons persistants `DynamicItem`, cartes
`#vitrine`) ; le cog boutique branche livraisons, échéances, départs et `/setup boutique`. Le titre perso
est un objet `title:perso` du catalogue, jamais vendu directement, dont le texte vit dans une table à part
et voyage dans `ProfileStyle.custom_title`.

**Tech Stack :** Python 3.13, discord.py 2.7 (composants v2, `DynamicItem`, `Modal`), asyncpg, pytest, ruff.

**Spec :** `docs/grande-maj/02-lot3b-demandes-design.md`

## Global Constraints

- Prix : titre perso 8 000, rôle perso 15 000, mise en avant 1 500. Échéance 48 h.
- Limites : titre 20 caractères ; rôle : nom 32, couleur `#RRGGBB` ; mise en avant : titre 80, texte 300,
  lien et image facultatifs en `http(s)://`. Une mise en avant par semaine (lundi → dimanche, Paris) ; ne
  comptent que les demandes en attente ou acceptées.
- Une seule demande en attente par membre et par type.
- Toute publication en `discord.AllowedMentions.none()` ; texte libre passé par `render.clean_text` avant dessin.
- Rôle perso : `Permissions.none()`, `hoist=False`, `mentionable=False`, placé **au-dessus** des rôles de couleur.
- Rien avant le lancement (`levels_service.active_season` None) : pas de catégorie, demande refusée.
- Grand livre : `shop_hold:<id>` au débit, `shop_refund:request:<id>` au remboursement (comme la boutique,
  le prix est retiré du jeu, pas versé à la banque).
- Migration `043_shop_requests.sql`. TDD, suite verte, `uv run ruff check bot tests`. Pas de commit
  (le propriétaire commite) : les étapes « commit » sont sautées.
- Commentaires de code en anglais, textes visibles en français.

## Review Focus

1. Deux modos cliquent Accepter (ou Accepter et Refuser) en même temps : un seul effet — test tâche 2.
2. Un texte contenant `@everyone`, `<@&id>` ou `<@id>` : aucune mention partie (staff, vitrine, MP) — test tâche 3.
3. La livraison échoue (Discord refuse le rôle, `#vitrine` introuvable, membre parti pour un rôle) : la
   demande reste en attente, rien n'est débité deux fois ni livré à moitié — test tâche 4.
4. Le message staff a été supprimé : l'échéance rembourse quand même — test tâche 4.
5. Le menu des titres de la cabine dépasse 25 options avec le titre perso — test tâche 1.

---

### Task 1: titre perso dans le style, table et objet

**Files :**
- Create : `bot/db/migrations/043_shop_requests.sql`
- Modify : `bot/cogs/shop/catalog.py`, `bot/cogs/shop/style.py`, `bot/cogs/shop/service.py`,
  `bot/cogs/shop/fitting.py`, `bot/cogs/shop/views.py` (passage du texte au menu)
- Test : `tests/test_shop_requests.py` (nouveau), `tests/test_shop_service.py`

**Interfaces :**
- Produit : migration — `shop_requests` (id BIGSERIAL, guild_id, user_id, kind TEXT CHECK in
  ('title','role','feature'), content JSONB, amount INT, status TEXT DEFAULT 'pending' CHECK in
  ('pending','accepted','refused','expired'), created_at, expires_at, staff_channel_id, staff_message_id,
  decided_by, decided_at, reason ; index unique partiel (guild_id, user_id, kind) WHERE status = 'pending') ;
  `shop_custom_titles` (guild_id, user_id, text, PK (guild_id, user_id)) ; `shop_custom_roles` (guild_id,
  user_id, role_id, PK) ; `shop_config` + `staff_channel_id`, `vitrine_channel_id`.
- `Item.on_request: bool = False` ; `catalog.CUSTOM_TITLE = "title:perso"`, objet
  `Item("title:perso", "Titre perso", "titre", 8000, on_request=True)` ;
  `ProfileStyle.custom_title: str | None = None` (non stocké dans `profile_style`) ;
  `resolve` : `title:perso` → `clean_text(custom_title)` ; `service.get_style` et `service.looks`
  remplissent `custom_title` ; `service.validate` refuse un objet `on_request` (raison `"request"`) ;
  `fitting.page_items` et `slot_options` ne montrent `title:perso` qu'à son possesseur, libellé
  `✍️ <texte>`.

- [ ] **Étape 1 : tests (rouges)** :
  `test_custom_title_resolves_to_its_text` (style `title:perso`, custom_title « Le Roi » → `Resolved.title == "Le Roi"`) ;
  `test_custom_title_without_text_is_no_title` ; `test_custom_title_is_never_sold` (`checkout(["title:perso"])` → reason `"request"`,
  solde intact) ; `test_shop_pages_hide_the_custom_title` (`page_items("titre", p)` sur toutes les pages, pas de `title:perso`) ;
  `test_fitting_offers_the_custom_title_to_its_owner` (possédé + texte → option `("✍️ Le Roi · …", "title:perso", …)`,
  non possédé → absente) ; `test_title_menu_stays_within_25` (tout possédé + titre perso → ≤ 25 options) ;
  `test_get_style_carries_the_custom_title` (faux pool : la requête renvoie le texte).
- [ ] **Étape 2 :** rouge. **Étape 3 :** implémenter. **Étape 4 :** vert + suite complète.

### Task 2: service des demandes

**Files :**
- Create : `bot/cogs/shop/requests.py`
- Test : `tests/test_shop_requests.py`

**Interfaces :**
- Consomme : tâche 1 (tables, `title:perso`), `service._transaction`, `service._lock_balance`,
  `service._insert_item`, `currency_service.adjust`.
- Produit :
  - `Kind = Literal["title", "role", "feature"]` ; `KINDS: dict[Kind, RequestKind]` avec
    `RequestKind(kind, name, price, emoji, description)` ; `EXPIRY = dt.timedelta(hours=48)`.
  - `clean(kind, fields: dict[str, str]) -> dict[str, str]` (pure ; lève `RequestError(reason)` avec
    reason ∈ `"empty"`, `"length"`, `"color"`, `"link"`, `"image"`) ; couleur normalisée en `#rrggbb`.
  - `week_start(now: dt.datetime) -> dt.datetime` (lundi 00:00 Paris, aware).
  - `Request` (dataclass : id, guild_id, user_id, kind, content, amount, status, expires_at,
    staff_channel_id, staff_message_id).
  - `async submit(guild_id, user_id, kind, content, *, now=None) -> Outcome` ; `Outcome(ok, reason,
    request: Request | None, balance: int | None)` ; reasons `"closed"`, `"funds"`, `"pending"`, `"weekly"`.
  - `async accept(request_id, moderator_id, deliver) -> Outcome` où `deliver: Callable[[conn, Request],
    Awaitable[None]]` s'exécute dans la transaction ; reasons `"decided"` (plus en attente),
    `"delivery"` (exception de `deliver`, message dans `Outcome.detail`).
  - `async refuse(request_id, moderator_id, reason) -> Outcome` (rembourse) ; `async expire_due(guild_id,
    *, now=None) -> list[Request]` (rembourse chaque demande échue) ; `async set_staff_message(request_id,
    channel_id, message_id)`.
  - `async store_title(conn, guild_id, user_id, text)` (texte + objet `title:perso` s'il manque) ;
    `async custom_role_id(guild_id, user_id) -> int | None` ; `async set_custom_role(conn, guild_id,
    user_id, role_id)` ; `async drop_custom_role(guild_id, user_id) -> int | None` ;
    `async custom_role_ids(guild_id) -> list[int]`.
  - SQL isolé dans des fonctions `_insert_request`, `_lock_request`, `_set_status`, `_pending`,
    `_weekly`, `_due` (remplacées par un faux dans les tests, avec un verrou par demande).

- [ ] **Étape 1 : tests (rouges)** :
  `test_clean_rejects_bad_fields` (paramétré : titre de 21 caractères → length ; couleur `rouge` → color ;
  lien `ftp://x` → link ; image `javascript:` → image ; titre vide → empty) ; `test_clean_normalises_the_colour`
  (`#FF8800` → `#ff8800`, `ff8800` → `#ff8800`) ; `test_week_start_is_monday_paris` (dimanche 23:30 Paris
  → lundi précédent ; lundi 00:10 → ce lundi) ; `test_submit_debits_and_records` (solde −8 000, grand livre
  `shop_hold:<id>`, statut pending, échéance +48 h) ; `test_submit_refusals` (saison fermée → closed, solde
  insuffisant → funds sans débit, deuxième titre en attente → pending, deuxième mise en avant de la semaine
  → weekly ; une mise en avant refusée ne compte pas) ; `test_accept_delivers_once_under_a_double_click`
  (deux `accept` concurrents → `deliver` appelé une fois, l'autre `decided`) ; `test_accept_and_refuse_race`
  (un seul gagne, pas de remboursement si accepté) ; `test_failed_delivery_keeps_it_pending` (deliver lève →
  reason delivery, statut pending, solde inchangé) ; `test_refuse_refunds` (`shop_refund:request:<id>`) ;
  `test_expire_due_refunds_only_old_pending` ; `test_store_title_grants_the_item_once`.
- [ ] **Étape 2 :** rouge. **Étape 3 :** implémenter. **Étape 4 :** vert + suite complète.

### Task 3: formulaires, carte staff et boutons

**Files :**
- Create : `bot/cogs/shop/requests_ui.py`
- Modify : `bot/cogs/shop/views.py` (`ShopView` : catégorie « ✍️ Sur demande »), `bot/cogs/shop/cog.py`
  (`/boutique` passe `ask`, enregistre `RequestButton` avec `bot.add_dynamic_items`)
- Test : `tests/test_shop_requests_ui.py`

**Interfaces :**
- Consomme : tâche 2.
- Produit :
  - `ShopView(..., ask: Ask | None = None)` où `Ask = Callable[[discord.Interaction, Kind], Awaitable[None]]` ;
    sans `ask`, la catégorie n'existe pas ; avec, option `("✍️ Sur demande", "demande")` en dernier ; la
    page liste les trois `KINDS` avec un bouton « Demander · <prix> » (désactivé si solde < prix).
  - `RequestModal(kind, on_submit)` : champs selon le type (titre : `texte` ; rôle : `nom`, `couleur` ;
    mise en avant : `titre`, `lien`, `texte` en paragraphe, `image`) ; `on_submit(interaction, fields)`.
  - `staff_embed(request, member_name) -> discord.Embed` ; `vitrine_embed(request, member) -> discord.Embed` ;
    `decided_embed(embed, text) -> discord.Embed`.
  - `RequestButton(DynamicItem, template=r"shopreq:(?P<action>accept|refuse):(?P<id>\d+)")` ;
    `staff_view(request_id) -> discord.ui.View` ; les callbacks appellent `ShopCog.accept_request(interaction,
    id)` / ouvrent `RefuseModal(id)` qui appelle `ShopCog.refuse_request(interaction, id, motif)`.
  - `REFUSALS_REQUEST: dict[str, str]` (textes FR des raisons de `clean` et `submit`).
  - `ShopCog.ask(interaction, kind)` (ouvre le formulaire), `ShopCog.submit_request(interaction, kind,
    fields)` : `clean` → `submit` → message staff (`staff_embed` + `staff_view`, `AllowedMentions.none()`)
    → `set_staff_message` → réponse éphémère.

- [ ] **Étape 1 : tests (rouges)** :
  `test_shop_view_offers_requests_only_with_ask` ; `test_request_page_lists_the_three_with_prices`
  (`8 000`, `15 000`, `1 500`, bouton désactivé si solde 1 000 pour le titre) ;
  `test_modal_fields_per_kind` (noms et `max_length` : 20 ; 32/7 ; 80/200/300/200) ;
  `test_request_button_round_trips_its_id` (custom_id `shopreq:accept:42` → action accept, id 42) ;
  `test_submit_request_posts_to_staff_without_mentions` (contenu `@everyone <@&1>` : `send` appelé avec
  `allowed_mentions` dont `everyone`/`roles`/`users` sont faux, `set_staff_message` appelé) ;
  `test_submit_request_refusal_is_explained` (couleur invalide → message éphémère « couleur », pas de débit) ;
  `test_no_staff_channel_means_no_category` (`/boutique` sans salon staff → `ask=None`).
- [ ] **Étape 2 :** rouge. **Étape 3 :** implémenter. **Étape 4 :** vert + suite complète.

### Task 4: livraisons, décisions, échéances, départs, configuration

**Files :**
- Modify : `bot/cogs/shop/cog.py`, `bot/cogs/shop/roles.py`, `bot/cogs/setup/cog.py`
- Test : `tests/test_shop_requests_ui.py`, `tests/test_shop_roles.py`

**Interfaces :**
- Consomme : tâches 2 et 3.
- Produit :
  - `ShopCog.accept_request(interaction, request_id)` : saison fermée → refus ; `requests.accept` avec la
    livraison du type, puis carte staff « ✅ Acceptée par <modo> » (sans boutons) et MP au membre ;
    `"delivery"` → réponse éphémère au modo avec la cause, rien d'autre ne change.
  - Livraisons : titre → `requests.store_title` ; rôle → `roles.custom_role(guild, member, name, colour,
    existing_id)` crée ou édite le rôle, le place juste sous le rôle du bot (donc au-dessus des couleurs) et
    l'ajoute au membre, puis `set_custom_role` ; membre parti → exception « membre parti » ;
    mise en avant → message dans `#vitrine` (`vitrine_embed`, `AllowedMentions.none()`) + fil
    `create_thread(name=titre[:100])` ; salon introuvable → exception.
  - `ShopCog.refuse_request(interaction, request_id, motif)` → `requests.refuse`, carte « ❌ Refusée par
    <modo> : motif », MP avec motif et montant rendu.
  - `ShopCog.hourly` appelle d'abord `expire_requests(guild_id)` (même hors saison) : `expire_due`, carte
    « ⌛ Expirée, remboursée » (échec d'édition ignoré), MP.
  - `@commands.Cog.listener() on_member_remove` : `drop_custom_role` puis suppression du rôle Discord
    (erreur journalisée).
  - `/setup boutique` gagne `staff: TextChannel | None`, `vitrine: TextChannel | None` (enregistrés dans
    `shop_config`) ; après le placement des couleurs, `roles.raise_custom_roles(guild, ids)` remonte les
    rôles perso au-dessus.

- [ ] **Étape 1 : tests (rouges)** :
  `test_accept_title_stores_it_and_tells_the_member` ; `test_accept_role_creates_it_above_colours`
  (faux guild : `create_role` avec `Permissions.none()`, `mentionable=False`, `hoist=False`, couleur ;
  `edit_role_positions` met le rôle à `top - 1`) ; `test_second_role_request_edits_the_same_role` ;
  `test_role_delivery_refused_keeps_it_pending` (`create_role` lève `Forbidden` → modo prévenu, statut
  pending, pas de MP) ; `test_role_for_a_member_who_left_is_not_delivered` ;
  `test_accept_feature_posts_to_vitrine_with_a_thread` (mentions coupées, fil créé) ;
  `test_feature_without_vitrine_is_not_delivered` ; `test_refuse_dms_the_reason` ;
  `test_expiry_survives_a_deleted_staff_message` (`fetch_message` lève `NotFound` → remboursé quand même) ;
  `test_hourly_expires_even_before_the_season` ; `test_member_leaving_drops_their_role` ;
  `test_setup_shop_stores_staff_and_vitrine` ; `test_raise_custom_roles_puts_them_above_colours`.
- [ ] **Étape 2 :** rouge. **Étape 3 :** implémenter. **Étape 4 :** vert + suite complète.

### Task 5: guide de test et suivi

**Files :**
- Modify : `docs/grande-maj/test-serveur.md` (nouveau § « Demandes validées »), `docs/grande-maj/AVANCEMENT.md`,
  `docs/grande-maj/README.md` (tableau des sous-projets), `docs/grande-maj/02-economie-niveaux-design.md`
  (salon vocal perso et épingle retirés), `../../AVANCEMENT.md`

- [ ] **Étape 1 :** scénario : `/setup boutique staff:#staff vitrine:#vitrine` ; trois demandes ; accepter le
  titre (le porter dans `/profil-modifier`, le voir sur le profil et le podium) ; refuser le rôle avec un
  motif (MP, remboursement) ; refaire la demande de rôle et l'accepter (couleur visible, au-dessus d'une
  couleur achetée) ; accepter une mise en avant (carte + fil dans `#vitrine`, aucune mention) ; deuxième
  mise en avant la même semaine refusée ; échéance : `UPDATE shop_requests SET expires_at = NOW() WHERE
  status = 'pending';` puis attendre le passage horaire (ou redémarrer le bot).
- [ ] **Étape 2 :** suivi mis à jour ; suite complète et ruff.
