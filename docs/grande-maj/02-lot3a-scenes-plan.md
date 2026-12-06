# Lot 3a bis — éditions dessinées : plan d'implémentation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal :** les pièces d'une édition limitée portent un contour à effet (flammes, givre…) et un fond en
scène dessinés par le bot, partout où un cadre ou un fond s'affiche.

**Architecture :** un module `bot/render/editions.py` contient six scènes et six effets (repris de
l'essai `scratchpad/spike_editions.py`), mis en cache. `render.styled_frame` reçoit un effet facultatif ;
le catalogue lie un cadre à un effet et un fond à une scène ; `Resolved` transporte la scène jusqu'à
la carte de profil ; la vitrine dessine le bandeau avec les vraies pièces.

**Tech Stack :** Python 3.13, Pillow, pytest, ruff (`uv run`).

**Spec :** `docs/grande-maj/02-lot3a-scenes-design.md`

## Global Constraints

- Tests d'abord (TDD), suite verte, `uv run ruff check bot tests` propre. Pillow seulement.
- Commentaires de code en anglais ; textes visibles en français.
- Pas de commit (CLAUDE.md : le propriétaire commite) : les étapes « commit » sont sautées.
- Un effet ou une scène inconnus retombent sur l'anneau / le dégradé, sans erreur.
- Dessin déterministe (graine fixe par clé) et mis en cache par taille.
- Clés `frame:lol2027`, `bg:lol2027`, `title:lol2027`, `pack:lol2027` inchangées.

## Review Focus

1. Podium : un contour à effet est plus grand ; l'avatar doit rester à la même hauteur qu'avec un
   anneau simple (placement par le centre, pas par le bas) — test en tâche 2.
2. Texte lisible sur une scène claire (Été) : la carte de profil assombrit la scène — test en tâche 2.
3. Petites tailles (vitrine 96 px, podium) : l'effet reste visible et ne déborde pas de l'image
   renvoyée — test en tâche 1.
4. Premier dessin d'une scène sous une seconde — test en tâche 1.
5. Le cache ne doit pas renvoyer une image partagée qu'un appelant modifie (copie) — test en tâche 1.

---

### Task 1: module des scènes et des effets

**Files :**
- Create : `bot/render/editions.py`
- Modify : `bot/render/core.py` (`styled_frame`), `bot/render/__init__.py`
- Test : `tests/test_render_editions.py`

**Interfaces :**
- Produit : `SCENE_KEYS = ("nouvel_an", "valentin", "ete", "halloween", "worlds", "noel")`,
  `EFFECT_KEYS = ("flammes", "coeurs", "soleil", "toiles", "etoiles", "givre")` ;
  `scene(key: str, size: tuple[int, int]) -> Image.Image | None` (RGB, copie neuve, dessinée en
  1080×1350 puis recadrée/redimensionnée façon « cover ») ;
  `effect_frame(disc: Image.Image, key: str) -> Image.Image | None` (RGBA carré, disque centré, l'effet
  autour) ; `render.styled_frame(disc, colors, glow=False, effect: str | None = None)` délègue à
  `effect_frame` quand l'effet est connu.

- [ ] **Étape 1 : tests (rouges)** :
  `test_every_scene_has_the_requested_size_and_is_deterministic` (chaque clé, taille (540, 675) ;
  deux appels → mêmes octets) ; `test_scene_cache_returns_a_copy` (modifier l'image renvoyée ne
  change pas le prochain appel) ; `test_unknown_scene_or_effect_is_none` ;
  `test_first_scene_draw_is_under_a_second` (cache vidé, chaque scène < 1,0 s) ;
  `test_effect_frame_centres_the_disc_and_stays_inside` (tailles 96, 160, 240, 280 : image plus large
  que le disque, pixel central = pixel central du disque, bords extérieurs (1 px) transparents) ;
  `test_styled_frame_with_an_unknown_effect_is_the_plain_ring` (mêmes octets que sans effet).
- [ ] **Étape 2 :** rouge. **Étape 3 :** implémenter en reprenant l'essai ; Saint-Valentin allégé
  (moins de cœurs, plus nets), chauves-souris d'Halloween plus grosses ; effets dessinés ×4 puis
  réduits, tailles relatives au disque. **Étape 4 :** vert. Aperçu visuel de chaque scène et effet.

### Task 2: catalogue, profil, podium, carte de niveau

**Files :**
- Modify : `bot/cogs/shop/catalog.py`, `bot/cogs/shop/style.py`, `bot/cogs/profile/card.py`,
  `bot/cogs/rankings/podium.py`, `bot/cogs/levels/cards.py`
- Test : `tests/test_shop_editions.py`, `tests/test_style_everywhere.py`

**Interfaces :**
- Consomme : tâche 1.
- Produit : `FrameStyle.effect: str | None = None` ; `catalog.SCENES: dict[str, str]` (slug de fond →
  clé de scène) ; `Resolved.scene: str | None` ; lol2027 : cadre « Flammes de la saison »
  (effet `flammes`), fond « Feu d'artifice » (scène `nouvel_an`), titre « Saison 2027 ».
  Tous les appels `render.styled_frame(..., frame.colors, frame.glow)` passent `effect=frame.effect`.

- [ ] **Étape 1 : tests (rouges)** : `resolve` d'un style lol2027 → `scene == "nouvel_an"` et
  `frame.effect == "flammes"` ; noms des pièces lol2027 ; `render_profile` avec la scène ≠ même rendu
  avec le dégradé, et la zone du pseudo est plus sombre que la scène brute (moyenne de luminance) ;
  podium : même ordonnée de centre d'avatar avec et sans effet ; carte de niveau rendue avec l'effet
  (PNG valide, plus d'octets non transparents autour de l'avatar).
- [ ] **Étape 2 :** rouge. **Étape 3 :** implémenter. **Étape 4 :** vert + suite complète.

### Task 3: bandeau de la vitrine, guide de test, suivi

**Files :**
- Modify : `bot/cogs/shop/showcase.py` (`_with_banner`), `docs/grande-maj/test-serveur.md` (§ 4 sexies),
  `docs/grande-maj/AVANCEMENT.md`, `../../AVANCEMENT.md`
- Test : `tests/test_shop_showcase.py`

- [ ] **Étape 1 : test (rouge)** : `test_banner_shows_the_edition_scene` — le bandeau appelle
  `editions.scene("nouvel_an", …)` et `styled_frame(..., effect="flammes")` (patchés, appelés une fois).
- [ ] **Étape 2 :** rouge. **Étape 3 :** le bandeau montre la vignette de la scène et le disque avec
  l'effet. **Étape 4 :** vert ; aperçu visuel du bandeau et d'une carte de profil lol2027.
- [ ] **Étape 5 :** guide : à l'étape « acheter le pack », vérifier le profil (fond feu d'artifice,
  contour flammes), le podium et la carte de niveau ; suivi mis à jour.
