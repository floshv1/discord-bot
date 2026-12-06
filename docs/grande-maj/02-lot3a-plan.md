# Lot 3a — Or du serveur et éditions limitées : plan d'implémentation

> **06/12/2026 : l'Or du serveur est abandonné.** Seules les tâches 1 à 3 et 7 (éditions) restent
> dans le code ; les tâches 4 à 6 ont été exécutées puis retirées.

> **Pour les agents :** sous-skill requis : superpowers:subagent-driven-development (recommandé) ou
> superpowers:executing-plans, tâche par tâche. Les étapes sont des cases à cocher (`- [ ]`).

**Objectif :** un Or du serveur qu'on prend à quelqu'un à tout moment (prix montant) et des
éditions limitées saisonnières, la première ouvrant le 15/01/2027.

**Architecture :** tout vit dans la boutique (`bot/cogs/shop/`). Les éditions sont des objets du
catalogue avec une fenêtre de dates ; un « pack » donne trois objets via `grants`, comme les couleurs.
L'Or a son module `crown.py` (règles pures + transaction de prise) et un rôle à part des couleurs.
Une tâche horaire de `ShopCog` ouvre/ferme les éditions, redessine la vitrine et resynchronise le rôle.

**Stack :** Python 3.13, discord.py 2.7 (composants v2), asyncpg, Pillow, pytest (+ AsyncMock), ruff, `uv run`.

**Spec :** `docs/grande-maj/02-lot3a-or-editions-design.md` (et `02-economie-niveaux-design.md` § 4).

## Contraintes globales

- Branche `feat/lot3a`, partie de `feat/niveaux-lot1` après le commit des corrections du 06/12.
- Rien n'est ouvert sans saison : `levels_service.active_season(guild_id) is None` → fermé (`CLOSED`).
- Or : départ **2 000** ; prix demandé = `max(2000, arrondi_dizaine(P × 1,20 × 0,95^jours))`, `jours` =
  jours entiers depuis la prise ; ancien porteur remboursé de **50 %** de son prix ; **protection 24 h**.
- Couleur de l'Or `#E8B931`, rôle « 👑 Or du serveur » **au-dessus** des rôles de couleur, **id rangé
  hors de `color_role_ids`** (sinon `apply_color` le retire au changement de couleur).
- Éditions : cadre 3 500, fond 2 000, titre 1 500, pack 6 000 (refusé si une des trois est possédée).
  Fenêtres en **dates de Paris, bornes incluses**. Hors fenêtre : ni achat ni cadeau ; le port reste.
- Édition livrée : `lol2027`, « Nouvelle saison LoL 2027 », 15/01/2027 → 29/01/2027 : cadre
  « Saison 2027 » (or `#C8AA6E` → bleu `#0AC8B9`, halo), fond « Faille de l'invocateur »
  (`#1E5A3C` → `#0A1428`), titre « Saison 2027 ». Clés `frame:lol2027`, `bg:lol2027`, `title:lol2027`,
  `pack:lol2027`.
- Grand livre : `shop:<clé>` (inchangé), `crown_take:<id>` (preneur, négatif), `crown_house:<id>`
  (banque, positif), `crown_refund:<id>` (ancien porteur, positif) et `crown_house_refund:<id>`
  (banque, négatif). `<id>` = id du règne créé.
- Annonces : salon d'annonce des niveaux (`levels_config.announce_channel_id`), `AllowedMentions.none()`.
- Migrations `042_editions.sql`, `043_crown.sql`. Clés d'objet jamais renommées. Textes en français,
  code et commentaires en anglais. TDD, suite verte, `uv run ruff check bot tests activity`.

## Review Focus

1. Deux membres cliquent « Prendre l'Or » à la même seconde : un seul paie, l'autre lit « le prix a
   changé » ; personne n'est débité deux fois (test `test_take_refuses_a_stale_price`, tâche 4).
2. Limites de fenêtre à minuit **heure de Paris** (pas UTC) : en vente le 29/01 à 23:59, plus le
   30/01 à 00:00 (`test_on_sale_bounds_are_paris_dates`, tâche 1).
3. L'ancien porteur a quitté le serveur : il est quand même remboursé, la prise réussit sans retrait
   de rôle (`test_take_when_old_holder_left`, tâche 5).
4. Pack acheté puis pièce isolée, ou l'inverse : jamais deux fois le même objet payé
   (`test_pack_refused_when_a_piece_is_owned`, tâche 1 ; `test_piece_owned_through_pack`, tâche 1).
5. `terminer` pendant une protection : l'Or est remis à personne quand même, le badge va au dernier
   porteur (`test_finish_resets_the_crown_and_badges_the_holder`, tâche 5).

---

### Task 1: catalogue des éditions

**Fichiers :**
- Modifier : `bot/cogs/shop/catalog.py`
- Test : `tests/test_shop_editions.py` (créer)

**Interfaces :**
- Produit : `Edition(key: str, name: str, start: dt.date, end: dt.date)` (frozen) ;
  `EDITIONS: dict[str, Edition]` ; `Item.edition: str | None = None` ; `Category` gagne `"pack"`
  (`CATEGORY_NAMES["pack"] = "Packs"`, `PREFIX_CATEGORY["pack"] = "pack"`) ;
  `paris_today() -> dt.date` ; `on_sale(item: Item, today: dt.date) -> bool` ;
  `open_edition(today: dt.date) -> Edition | None` ; `edition_items(key: str) -> list[Item]`
  (cadre, fond, titre puis pack).
- Les entrées `lol2027` sont ajoutées à `FRAMES`, `BACKGROUNDS`, `TITLES` (le style les résout comme
  les autres) mais ces objets sont construits avec `edition="lol2027"` et leurs prix d'édition, pas
  par les boucles génériques.

- [ ] **Étape 1 : tests (rouges)**

```python
def test_lol2027_edition_items_and_prices():
    keys = {i.key: i.price for i in catalog.edition_items("lol2027")}
    assert keys == {"frame:lol2027": 3500, "bg:lol2027": 2000, "title:lol2027": 1500, "pack:lol2027": 6000}
    assert catalog.BY_KEY["pack:lol2027"].grants == ("frame:lol2027", "bg:lol2027", "title:lol2027")

def test_on_sale_bounds_are_paris_dates():
    frame = catalog.BY_KEY["frame:lol2027"]
    assert not catalog.on_sale(frame, dt.date(2027, 1, 14))
    assert catalog.on_sale(frame, dt.date(2027, 1, 15)) and catalog.on_sale(frame, dt.date(2027, 1, 29))
    assert not catalog.on_sale(frame, dt.date(2027, 1, 30))
    assert catalog.on_sale(catalog.BY_KEY["frame:neon"], dt.date(2030, 1, 1))  # not an edition
    # paris_today: 29/01 23:30 UTC is already 30/01 in Paris
    with patch.object(catalog, "_now", return_value=dt.datetime(2027, 1, 29, 23, 30, tzinfo=dt.UTC)):
        assert catalog.paris_today() == dt.date(2027, 1, 30)

def test_open_edition():
    assert catalog.open_edition(dt.date(2027, 1, 20)).key == "lol2027"
    assert catalog.open_edition(dt.date(2027, 3, 1)) is None

def test_edition_items_resolve_on_the_profile():
    look = resolve(ProfileStyle(frame="frame:lol2027", background="bg:lol2027", title="title:lol2027"))
    assert look.frame.glow and look.title == "Saison 2027" and look.splash_champion is None

def test_pack_refused_when_a_piece_is_owned():
    pack = catalog.BY_KEY["pack:lol2027"]
    assert service.validate([pack], {"title:lol2027": 1}).reason == "owned"
    assert service.validate([pack], {}) is None

def test_piece_owned_through_pack():
    assert catalog.expand({"pack:lol2027": 1})["frame:lol2027"] == 1
    assert service.validate([catalog.BY_KEY["frame:lol2027"]], catalog.expand({"pack:lol2027": 1})).reason == "owned"
```

- [ ] **Étape 2 :** `uv run pytest tests/test_shop_editions.py -q` → échecs (attributs absents).
- [ ] **Étape 3 :** implémenter dans `catalog.py` (`_now()` renvoie `dt.datetime.now(dt.UTC)` pour
  être patchable ; Paris via `ZoneInfo("Europe/Paris")`) ; dans `service.validate`, un objet dont un
  `grants` est déjà possédé est refusé `"owned"`.
- [ ] **Étape 4 :** tests verts + `uv run pytest tests/test_shop*.py -q` (le test qui interdit le doré
  dans les couleurs doit rester vert : le cadre `lol2027` n'est pas une couleur).
- [ ] **Étape 5 :** commit `feat(shop): limited editions in the catalogue`.

### Task 2: la boutique respecte les fenêtres

**Fichiers :**
- Modifier : `bot/cogs/shop/service.py` (`checkout`, `Reason`), `bot/cogs/shop/fitting.py`
  (`page_items`, `slot_options`), `bot/cogs/shop/views.py` (`ShopView`), `bot/cogs/shop/cog.py`
  (message du motif)
- Test : `tests/test_shop_editions.py`, `tests/test_shop_service.py`

**Interfaces :**
- Consomme : tâche 1.
- Produit : `Reason` gagne `"unavailable"` ; `checkout` refuse (sans débit) si un objet n'est pas
  `on_sale(item, catalog.paris_today())`, cadeau compris ; `page_items(category: str, page: int,
  today: dt.date | None = None)` : la catégorie virtuelle `"edition"` liste `edition_items` de
  l'édition ouverte, les autres catégories excluent les objets hors vente ; `slot_options(...,
  today: dt.date | None = None)` montre un objet d'édition s'il est possédé **ou** en vente ;
  `ShopView` ajoute en tête du menu l'option « ⏳ Édition limitée · jusqu'au 29/01 » (valeur
  `"edition"`) seulement si `open_edition(today)` n'est pas None.

- [ ] **Étape 1 : tests (rouges)**

```python
async def test_checkout_refuses_an_edition_out_of_its_window(db):  # fixture `db` (FakeDB) de test_shop_service.py
    with patch.object(catalog, "paris_today", return_value=dt.date(2027, 2, 1)):
        result = await service.checkout(1, 1, ["frame:lol2027"])
    assert result.reason == "unavailable" and db.ledger == []

def test_edition_category_only_while_open():
    items, _ = fitting.page_items("edition", 0, dt.date(2027, 1, 20))
    assert [i.key for i in items] == ["frame:lol2027", "bg:lol2027", "title:lol2027", "pack:lol2027"]
    assert fitting.page_items("edition", 0, dt.date(2027, 3, 1))[0] == []
    assert "frame:lol2027" not in [i.key for i in fitting.page_items("cadre", 0, dt.date(2027, 3, 1))[0]]

def test_owned_edition_stays_wearable_after_its_window():
    values = [v for _, v, _ in fitting.slot_options("frame", {"frame:lol2027": 1}, [], None,
                                                     owned_only=False, today=dt.date(2027, 6, 1))]
    assert "frame:lol2027" in values
    values = [v for _, v, _ in fitting.slot_options("frame", {}, [], None, owned_only=False,
                                                     today=dt.date(2027, 6, 1))]
    assert "frame:lol2027" not in values
```

  Plus un test de `ShopView` : l'option `"edition"` est présente le 20/01 et absente le 01/03 (patcher
  `catalog.paris_today`). Ce test de checkout va dans `tests/test_shop_service.py`, qui définit la
  fixture `db` (faux en mémoire des helpers `_lock_balance`, `_owned_rows`, `_insert_item`).
- [ ] **Étape 2 :** rouge. **Étape 3 :** implémenter ; message de `"unavailable"` dans le cog :
  « ⏳ Cette édition limitée n'est plus en vente. » **Étape 4 :** vert + suite boutique.
- [ ] **Étape 5 :** commit `feat(shop): sell limited editions only in their window`.

### Task 3: vitrine et annonce des éditions

**Fichiers :**
- Créer : `bot/db/migrations/042_editions.sql` : `shop_editions_announced (guild_id BIGINT,
  edition TEXT, announced_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), PRIMARY KEY (guild_id, edition))`
- Modifier : `bot/cogs/shop/showcase.py` (`render_showcase(edition: Edition | None = None)` : bandeau
  « ⏳ ÉDITION LIMITÉE · <nom> · jusqu'au jj/mm » en haut, et section des trois objets), `bot/cogs/shop/cog.py`
- Test : `tests/test_shop_showcase.py`

**Interfaces :**
- Consomme : `catalog.open_edition`, `catalog.paris_today`.
- Produit : `ShopCog.ticker` (`tasks.loop(hours=1)`, démarré dans `cog_load`, attend `wait_until_ready`)
  qui appelle `ShopCog.hourly(guild_id)` : si saison ouverte et édition ouverte non annoncée →
  `INSERT … ON CONFLICT DO NOTHING RETURNING` ; si une ligne est créée, annonce « ⏳ **Édition
  limitée : <nom>** — cadre, fond et titre jusqu'au jj/mm, dans `/boutique`. » ; puis
  `refresh_showcase` si l'édition ouverte a changé depuis le dernier passage (`self._shown_edition`,
  `"init"` au démarrage pour toujours redessiner une fois). `refresh_showcase` passe
  `open_edition(paris_today())` à `render_showcase`. La tâche 5 ajoute la resynchronisation du rôle
  de l'Or dans `hourly`.
- Produit : `async def announce(bot, guild_id: int, text: str) -> None` dans
  `bot/cogs/shop/announce.py` (créer) : poste dans `levels_config.announce_channel_id`, mentions
  désactivées, n'échoue jamais (log).

- [ ] **Étape 1 : tests (rouges)** : `render_showcase(catalog.EDITIONS["lol2027"])` rend un PNG de
  largeur `WIDTH` ; `hourly` le 20/01 annonce une fois (deux appels → `announce` attendu une fois,
  la 2e insertion renvoie `None`) ; le 01/03 n'annonce rien ; sans saison, rien ; `hourly` appelle
  `refresh_showcase` au premier passage puis seulement quand l'édition change.
- [ ] **Étape 2 :** rouge. **Étape 3 :** implémenter. Vérifier l'image à l'œil (aperçu dans le
  scratchpad) : rien ne déborde, la hauteur s'adapte (`HEIGHT` + hauteur du bandeau).
- [ ] **Étape 4 :** vert. **Étape 5 :** commit `feat(shop): announce and show the open edition`.

### Task 4: l'Or, règles et transaction de prise

**Fichiers :**
- Créer : `bot/db/migrations/043_crown.sql` :
  `crown_reigns (id BIGSERIAL PK, guild_id BIGINT NOT NULL, season INT NOT NULL, user_id BIGINT NOT NULL,
  paid INT NOT NULL, taken_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), lost_at TIMESTAMPTZ)` + index unique
  partiel `(guild_id) WHERE lost_at IS NULL` (un seul porteur) ;
  `crown_badges (guild_id BIGINT, season INT, user_id BIGINT NOT NULL, PRIMARY KEY (guild_id, season))` ;
  `ALTER TABLE shop_config ADD COLUMN IF NOT EXISTS crown_role_id BIGINT`.
- Créer : `bot/cogs/shop/crown.py`
- Test : `tests/test_crown.py`

**Interfaces :**
- Produit (pur) : `BASE = 2000`, `RAISE = 1.20`, `DECAY = 0.95`, `REFUND = 0.5`,
  `PROTECTION = dt.timedelta(hours=24)` ;
  `asking_price(paid: int | None, taken_at: dt.datetime | None, now: dt.datetime) -> int` ;
  `protected_until(taken_at: dt.datetime | None) -> dt.datetime | None` ;
  `Reign(id: int, user_id: int, paid: int, taken_at: dt.datetime)` ;
  `CrownResult(ok: bool, reason: Literal["ok","closed","holder","protected","price","funds","delivery"],
  price: int = 0, balance: int = 0, previous: Reign | None = None, refund: int = 0)`.
- Produit (base) : `current(guild_id) -> Reign | None` ;
  `take(guild_id, user_id, expected_price: int, *, now: dt.datetime | None = None, deliver: Deliver | None = None) -> CrownResult`.
  Helpers SQL patchables comme dans `shop/service.py` : `_lock_reign(conn, guild_id) -> Reign | None`
  (`FOR UPDATE`), `_close_reign(conn, reign_id)`, `_open_reign(conn, guild_id, season, user_id, paid) -> int`.
- Ordre dans la transaction : saison ouverte ? → `_lock_reign` → porteur = preneur ? → protégé ? →
  `asking_price(...) != expected_price` → `"price"` (avec le vrai prix) → verrou du portefeuille du
  preneur et solde → `_open_reign` (après `_close_reign`) → débit preneur / crédit banque → remboursement
  ancien porteur (`round(paid × 0,5)`) / débit banque → `deliver(conn)` (échec → `"delivery"`, tout annulé).
  Après commit : `achievements.poke(guild_id, user_id)`.

- [ ] **Étape 1 : tests (rouges)**

```python
NOW = dt.datetime(2027, 2, 1, 12, tzinfo=dt.UTC)

def test_asking_price():
    assert crown.asking_price(None, None, NOW) == 2000
    assert crown.asking_price(2000, NOW, NOW) == 2400
    assert crown.asking_price(2000, NOW - dt.timedelta(days=2, hours=1), NOW) == 2170  # 2400 × 0,95² = 2166 → 2170
    assert crown.asking_price(2000, NOW - dt.timedelta(days=60), NOW) == 2000          # jamais sous 2 000

def test_protection():
    assert crown.protected_until(NOW) == NOW + dt.timedelta(hours=24)
    assert crown.protected_until(None) is None

async def test_take_from_nobody(fake_crown):           # faux en mémoire : reign, soldes, grand livre
    result = await crown.take(1, 42, 2000, now=NOW)
    assert result.ok and fake_crown.ledger == [(42, -2000, "crown_take:1"), (0, 2000, "crown_house:1")]

async def test_take_refunds_half_to_the_old_holder(fake_crown):
    fake_crown.reign = crown.Reign(1, 7, 2000, NOW - dt.timedelta(days=2))
    result = await crown.take(1, 42, 2170, now=NOW)
    assert result.ok and result.refund == 1000
    assert (7, 1000, "crown_refund:2") in fake_crown.ledger and (0, -1000, "crown_house_refund:2") in fake_crown.ledger

async def test_take_refuses_a_stale_price(fake_crown):
    fake_crown.reign = crown.Reign(1, 7, 2000, NOW - dt.timedelta(days=2))
    result = await crown.take(1, 42, 2000, now=NOW)
    assert (result.ok, result.reason, result.price) == (False, "price", 2170) and fake_crown.ledger == []

async def test_take_refusals(fake_crown):
    fake_crown.reign = crown.Reign(1, 42, 2000, NOW - dt.timedelta(hours=1))
    assert (await crown.take(1, 42, 2400, now=NOW)).reason == "holder"
    assert (await crown.take(1, 9, 2400, now=NOW)).reason == "protected"
    fake_crown.reign, fake_crown.balances[9] = None, 100
    assert (await crown.take(1, 9, 2000, now=NOW)).reason == "funds" and fake_crown.ledger == []

async def test_failed_delivery_rolls_back(fake_crown):
    result = await crown.take(1, 42, 2000, now=NOW, deliver=AsyncMock(side_effect=RuntimeError))
    assert result.reason == "delivery" and fake_crown.reign is None and fake_crown.ledger == []
```

  Le faux (`fake_crown`) patche `_transaction`, `_lock_reign`, `_close_reign`, `_open_reign`,
  `currency_service.adjust`, `get_balance_locked` et `levels_service.active_season` ; il n'applique
  ses changements qu'à la sortie sans erreur du `_transaction` (sur le modèle de `FakeDB` dans
  `tests/test_shop_service.py`). Sans
  saison → `"closed"` (un test de plus).
- [ ] **Étape 2 :** rouge. **Étape 3 :** implémenter ; arrondi : `int(round(x / 10) * 10)`.
- [ ] **Étape 4 :** vert ; valider `043_crown.sql` (`uv run --with pglast python -c …`) et, si la base
  de test tourne, un `PREPARE` des requêtes de `crown.py` dans `discord-bot-dev-db-1`.
- [ ] **Étape 5 :** commit `feat(shop): the crown (server gold) can be taken at any time`.

### Task 5: rôle de l'Or, fin de saison, badge et succès

**Fichiers :**
- Modifier : `bot/cogs/shop/roles.py`, `bot/cogs/setup/cog.py` (`setup_shop`), `bot/cogs/levels/seasons.py`
  (`finish`), `bot/cogs/levels/cog.py` (`season_finish`), `bot/cogs/achievements/catalog.py`,
  `bot/cogs/achievements/service.py`, `bot/cogs/achievements/cog.py`, `bot/cogs/shop/cog.py`
- Test : `tests/test_crown.py`, `tests/test_shop_roles.py`, `tests/test_levels_seasons.py`, `tests/test_achievements.py`

**Interfaces :**
- Produit : `CROWN_ROLE_NAME = "👑 Or du serveur"`, `CROWN_COLOR = (232, 185, 49)` ;
  `ensure_crown_role(guild) -> tuple[int, bool]` (crée ou retrouve par nom ; `ensure_color_roles` le
  place **juste sous le rôle du bot**, les couleurs en dessous) ; `get_crown_role_id(guild_id) -> int | None`,
  `set_crown_role_id(guild_id, role_id)` (colonne `shop_config.crown_role_id`) ;
  `crown_delivery(guild, taker, role_id) -> Deliver` (ajoute le rôle au preneur, lève si refusé) ;
  `sync_crown_role(guild, holder_id: int | None, role_id: int | None) -> None` (retire le rôle à tout
  autre membre, le donne au porteur s'il ne l'a pas ; erreurs journalisées, jamais levées).
- `ShopCog.hourly` (tâche 3) appelle aussi `sync_crown_role`. `ShopCog.sync_crown(guild_id)` public.
- `seasons.finish` : dans sa transaction, avant `INSERT INTO seasons`, insère dans `crown_badges` le
  porteur courant (`ON CONFLICT DO NOTHING`) puis ferme le règne (`lost_at = NOW()`). Le prix repart
  donc à 2 000 (aucun règne ouvert). `LevelsCog.season_finish`, si `closed is not None`, appelle
  `ShopCog.sync_crown(guild_id)` (si le cog existe, erreurs journalisées).
- Succès `couronne` : « Couronné », « Prendre l'Or du serveur », 100, métrique `crown_takes`, seuil 1 ;
  requête : `COUNT(*)` des `currency_transactions` de raison `crown_take:%` depuis le lancement.
- Badges : `AchievementsCog.badge_options` ajoute `("Or · saison N", "crown:N")` pour chaque ligne de
  `crown_badges` du membre ; `badge_labels` rend `"Or · saison N"` pour `crown:N`.

- [ ] **Étape 1 : tests (rouges)** : `ensure_crown_role` réutilise un rôle existant du même nom ;
  `/setup boutique` enregistre `crown_role_id` et l'id n'est **pas** dans `color_role_ids` ;
  `apply_color` ne retire pas l'Or (le rôle n'est pas dans `role_ids`) ;
  `sync_crown_role` retire le rôle à un ancien porteur et le donne au porteur, ignore un porteur parti ;
  `test_take_when_old_holder_left` (prise réussie, remboursement crédité, `get_member` → None) ;
  `test_finish_resets_the_crown_and_badges_the_holder` (SQL de `finish` : insertion dans
  `crown_badges` puis `UPDATE crown_reigns SET lost_at`) ; métrique `crown_takes` et badge « Or · saison 1 ».
- [ ] **Étape 2 :** rouge. **Étape 3 :** implémenter. **Étape 4 :** vert + suite.
- [ ] **Étape 5 :** commit `feat(shop): crown role, season reset, badge and achievement`.

### Task 6: l'Or dans la boutique, la vitrine et les annonces

**Fichiers :**
- Modifier : `bot/cogs/shop/views.py`, `bot/cogs/shop/cog.py`, `bot/cogs/shop/showcase.py`
- Test : `tests/test_crown.py`, `tests/test_shop_showcase.py`

**Interfaces :**
- Consomme : `crown.current`, `crown.asking_price`, `crown.protected_until`, `crown.take`,
  `roles.crown_delivery`, `announce` (tâche 3).
- Produit : `crown_text(holder_name: str | None, price: int, protected: dt.datetime | None, now) -> str`
  dans `crown.py` : « 👑 Porté par **Bob** · prix pour le prendre : **2 880** » + « 🛡️ Protégé jusqu'à
  21:30 » (heure de Paris) ou « Personne ne porte l'Or · prix : 2 000 » ;
  `CrownView(price: int, take: Callable)` (éphémère, bouton « Payer 2 880 » + « Annuler ») ;
  `ShopCog.open_crown(interaction)` : saison fermée → `CLOSED` ; sinon message éphémère
  `crown_text` + `CrownView` (bouton désactivé si protégé ou si c'est le porteur) ;
  `ShopCog.take_crown(interaction, expected_price)` : `crown.take(..., deliver=crown_delivery(...))`,
  puis selon le motif : ok → « 👑 L'Or est à toi. » + annonce « 👑 **Flo** a pris l'Or à **Bob** pour
  2 880 » (ou « … a pris l'Or pour 2 000 ») + MP à l'ancien porteur « Tu as perdu l'Or du serveur :
  **Flo** l'a pris. Tu récupères 1 000 pièces. » + retrait du rôle à l'ancien porteur +
  `refresh_showcase` ; `"price"` → « Le prix a changé : 2 880. Réessaie. » ; `"protected"`,
  `"holder"`, `"funds"`, `"delivery"` (« Discord a refusé le rôle : rien n'a été débité. »).
- `ShopView` : option de menu « 👑 Or du serveur » (valeur `"crown"`) qui appelle `open_crown`.
- Vitrine : `window_embed` reçoit `crown_line: str | None` et l'ajoute en champ « 👑 Or du serveur » ;
  `ShowcaseView` gagne un 3e bouton persistant « Prendre l'Or » (`custom_id = "shop:showcase:crown"`)
  → `ShopCog.open_crown`. `refresh_showcase` calcule `crown_line` (saison ouverte seulement).

- [ ] **Étape 1 : tests (rouges)** : `crown_text` dans les trois états ; `take_crown` ok → annonce,
  MP et `refresh_showcase` attendus, `allowed_mentions` à `none` ; `"price"` → message avec le nouveau
  prix, aucune annonce ; bouton vitrine → `open_crown` ; `ShowcaseView` a 3 `custom_id` ;
  `open_crown` sans saison → `CLOSED`.
- [ ] **Étape 2 :** rouge. **Étape 3 :** implémenter. **Étape 4 :** vert + suite complète + ruff.
- [ ] **Étape 5 :** commit `feat(shop): take the crown from the shop and the window`.

### Task 7: guide de test et suivi

**Fichiers :**
- Modifier : `docs/grande-maj/test-serveur.md` (nouveau § « Lot 3a »), `docs/grande-maj/AVANCEMENT.md`,
  `../../AVANCEMENT.md` (entrée 9)

- [ ] **Étape 1 :** scénario de test : `/setup boutique` crée « 👑 Or du serveur » au-dessus des
  couleurs ; deux comptes se prennent l'Or (prix 2 000 → 2 400, remboursement 1 000, protection 24 h,
  annonce, MP) ; changer de couleur garde l'Or ; prix qui a changé entre deux clics ; pour l'édition,
  mettre temporairement la date du conteneur n'est pas possible : tester avec une édition de test
  datée du jour **dans une branche locale non commitée** (`EDITIONS["test"]`) ; `terminer` remet l'Or
  à personne et donne le badge.
- [ ] **Étape 2 :** suivi : lot 3a fait, migrations 042-043, à livrer **avant le 15/01** (merge après
  le lancement, puis déploiement Komodo).
- [ ] **Étape 3 :** commit `docs: lot 3a test scenario and progress`.
