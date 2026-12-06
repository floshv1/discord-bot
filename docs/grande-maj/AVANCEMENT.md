# Grande MAJ du bot : avancement (pour reprendre sur un autre appareil)

Dernière mise à jour : 05/12/2026 (soir). Vue d'ensemble et décisions : `README.md` (même dossier).

## Où on en est

| # | Sous-projet | État |
|---|---|---|
| 1 | Paris en forum, retrait de la Ligue des Champions | ✅ codé, testé sur le serveur de test ; commit `4a4e364` sur `feat/salons-paris-forum` (PR à ouvrir / merger) |
| — | Wrapped 2026 | ✅ mergé (PR #10), sortie le vendredi 04/12 à 20 h |
| 2 | Niveaux, saisons, économie, boutique | **lot 1 (noyau) codé et testé** sur `feat/niveaux-lot1` ; **lot 2 fait** (05/12, branche `feat/niveaux-lot1`, 1221 tests verts, ruff propre) ; lot 3 à planifier, après le lancement |
| 3 | Mini-jeux (sources de pièces) | à faire |
| 4 | Retour des suggestions | à faire |

Branche : tout (sous-projet 1, lot 1, lot 2) est sur `feat/niveaux-lot1`, à jour avec `main`
(4 commits d'avance). Une seule PR vers `main` suffit.

**Lancement prévu le 1er janvier 2027 à 00:00, programmé** (décidé le 05/12). Depuis le 05/12,
tant qu'aucune saison n'est ouverte, la prod se comporte comme l'ancien bot : indices LoLdle
25/50/100, nouveaux portefeuilles à 1 000, panneau des pièces inchangé, `/boutique`,
`/profil-modifier`, `/donner`, `/profil` fermés, `/help` sans les nouvelles sections, pas de
succès, `#classements` enregistré mais pas publié. **On peut donc merger à tout moment avant le lancement** ; choix du 05/12 : merger plus tard
(il faut juste que ce soit fait avant le 01/01, le temps des `/setup` et du `programmer`).
`/saison-admin programmer date:01/01/2027 heure:00:00` : à l'heure dite, le bot annule et rembourse
les paris ouverts, ouvre la saison 1 (tout à zéro), publie `#classements` et arrête les anciens,
réécrit le panneau des pièces, annonce dans le salon des niveaux. Migration `040_season_schedule.sql`.
Seuls changements visibles avant : les rôles « Niveau N » et « Couleur · … » créés par les `/setup`.

**Retours du test du 05/12 (faits)** : requête du solde de départ typée (`$3::BIGINT`, le lancement
plantait en vrai Postgres) ; podium : textes ajustés à leur marche (`render.fit_text`) ; titre et cadre
achetés branchés sur le podium, la carte de niveau, le classement texte et les images LoLdle
(`shop.service.looks`) ; vitrine de la boutique (`/setup boutique salon:`, `shop/showcase.py`,
migration `041_shop_showcase.sql`), fermée avec la date d'ouverture avant le lancement. Scénario :
`test-serveur.md` § 4 quinquies.

## Lot 1 : ce qui est fait

Design : `02-economie-niveaux-design.md` · plan : `02-lot1-noyau-plan.md` (10 tâches, toutes faites).
Suite : 1055 tests verts, ruff propre. Testé sur le serveur de test le 04/12 : tout fonctionne.

- `bot/render/` : kit de dessin commun (dégradés, panneaux translucides, avatars, barres) ; le
  Wrapped l'utilise.
- `bot/cogs/levels/` : XP messages (20, une fois par minute, ≥ 5 caractères, salons exclus) et
  vocal (à 2 minimum, hors AFK et sourds ; 1/min jusqu'à 2 h, 1 toutes les 2 min jusqu'à 6 h) ;
  courbe 200 × 1,1^(n-1) ; niveau de saison + niveau global ; pièces = 20 × niveau de saison ;
  rôles « Niveau 10 » … « Niveau 100 » sur le global ; carte image au changement de palier.
- `/setup niveaux`, `/saison-admin lancer|terminer|statut` (confirmation, refus si pari ouvert,
  remet pièces et XP à zéro, la maison garde sa réserve), `/xp-admin ajouter|retirer`.
- Nouveaux portefeuilles à 0 pièce (`STARTING_BALANCE = 0`).
- Gains : LoLdle 150/100/50 + 10 par jour de série (plafond + 100), anniversaire 500, une fois
  chacun (clé = raison dans l'historique des pièces), seulement pendant une saison.
- `/profil` (éphémère) : carte image niveaux, rang, barre d'XP, section LoL si lié à lol-amis ;
  aucun compteur brut (pas de spoil du Wrapped).
- `/setup classements` : podium niveaux de saison, podium vocal 7 jours, tops global + pièces,
  bouton « Ma position » ; mis à jour chaque heure et tout de suite après lancer/terminer ;
  les anciens classements vocal/pièces s'arrêtent (le panneau « Claim » reste).
- Migrations `037_levels.sql`, `038_rankings.sql`.
- Scénario de test : `test-serveur.md` § 4 bis.

## Prochaines étapes

1. **[toi]** Commit de `feat/niveaux-lot1`, PR (après celle de `feat/salons-paris-forum`).
2. Bascule de la prod du lot 1 : au moment de l'annonce de la MAJ (après le Wrapped), faire
   `/setup niveaux`, `/setup classements`, régler les paris ouverts, puis `/saison-admin lancer`.
3. ✅ Plan du **lot 2** écrit le 04/12 : `02-lot2-boutique-plan.md` (10 tâches). Listes arrêtées
   et **cabine d'essayage** au design § 11. Reste à trancher : « morceau en tête de file » et
   « pari sans frais » (design, Points ouverts), retirés par défaut.
   **Avant de merger le lot 1** : la CI échoue au lint sur `docs/grande-maj/cliches/render*.py`
   (9 erreurs ruff) ; les exclure de ruff ou les sortir du dépôt. Merger après la sortie du Wrapped
   (le lot 1 touche `wrapped/cards.py`) ; fusion avec `main` vérifiée le 04/12 : 1063 tests verts.
3 bis. ✅ Plan du lot 2 exécuté le 04/12 (10 tâches) : boutique, cabine d'essayage, `/profil-modifier`,
   rôles de couleur, prix des indices LoLdle 100/150/200, gel de série, `/donner`, collection LoLdle,
   25 succès, `/boutique-admin`. Migration `039_shop.sql`. Nouveau volume `bot_data` dans
   `compose.yml`. **[toi]** commit, puis scénario `test-serveur.md` § 4 ter.
3 ter. ✅ Lot 2 terminé le 05/12.
4. **Lancement de la MAJ** :
   1. ✅ (05/12) Testé sur le serveur de test : `test-serveur.md` § 4 ter (lot 2), § 4 quater (avant le
      lancement + lancement programmé) et § 4 quinquies (titres partout, vitrine).
   2. ✅ (06/12) « Morceau en tête de file » et « pari sans frais » : abandonnés.
   3. **Plus tard (décidé le 05/12), avant le 01/01** : PR `feat/niveaux-lot1` → `main`, merge ; vérifier que la stack Komodo a le volume `bot_data`.
   4. Sur le vrai serveur, en décembre : forum `#paris` + `/setup betting`, `/setup niveaux`,
      `/setup boutique salon:#boutique`, `/setup classements`, puis
      `/saison-admin programmer date:01/01/2027 heure:00:00` (et `/saison-admin statut` pour vérifier).
   5. Préparer l'annonce de la MAJ (`/announce`) à publier le 1er janvier ; ensuite supprimer à la
      main les anciens messages de classement.
<<<<<<< Updated upstream
5. **Lot 3a** (Or du serveur + éditions limitées) : design `02-lot3a-or-editions-design.md` et
   plan `02-lot3a-plan.md` (7 tâches) validés le 06/12. À livrer **avant le 15/01/2027** (édition
   « Nouvelle saison LoL »). Prochaine étape : **[toi]** commiter les corrections du 06/12 et ces deux
   docs sur `feat/niveaux-lot1`, puis créer `feat/lot3a` depuis cette branche ; ensuite exécuter le
   plan. Lot 3b (demandes validées, salon vocal perso) après ; épingle 24 h retirée.
=======
5. **Lot 3a** (éditions limitées) : design `02-lot3a-or-editions-design.md` et plan `02-lot3a-plan.md`
   validés le 06/12, **codé le 06/12** (non commité, dans la copie de travail de `feat/niveaux-lot1`,
   par-dessus les corrections du 06/12). **L'Or du serveur est abandonné le 06/12** (peu de joueurs
   s'y intéresseraient) : code retiré, sauvegardé dans `.git/lot3a-avec-or.diff`. Migration
   `042_editions`. **Éditions dessinées** (06/12, `02-lot3a-scenes-design.md` / `-plan.md`) : six
   scènes de fond et six contours à effet dessinés par le bot (`bot/render/editions.py`) ; l'édition
   du 15/01 = feux d'artifice + flammes ; les cinq autres (Saint-Valentin, Été, Halloween, Worlds,
   Noël) sont dessinées, à dater dans le catalogue avant chaque fenêtre. Suite verte, ruff propre.
   **Testé sur le serveur de test le 06/12 : OK** (annonce, vitrine, achat, pack, scène et flammes).
   Prochaines étapes :
   - **[toi]** séparer les deux lots de modifications : les corrections du 06/12 sont dans
     `.git/corrections-06-12.patch` ; commiter corrections + docs sur `feat/niveaux-lot1`, puis le
     lot 3a sur `feat/lot3a` ;
   - livrer **avant le 15/01/2027** (édition « Nouvelle saison LoL ») : merge après le lancement du
     01/01, puis déploiement Komodo.
   Lot 3b (demandes validées, salon vocal perso) après ; épingle 24 h retirée.
>>>>>>> Stashed changes
6. Puis le plan du **lot 3b** (demandes validées par un modo + `#vitrine`, salon vocal perso,
   épingle 24 h, enchères de l'Or, éditions limitées : design § 8 et § 10), le sous-projet
   « images partout », les sous-projets 3 et 4.

## Points mineurs de la relecture du lot 1 — ✅ tous corrigés le 06/12

- Paiement de palier : la saison est relue dans la transaction (`FOR SHARE`) ; une montée calculée
  juste avant `terminer` n'est plus payée dans la saison suivante.
- `terminer` garde les minutes vocales du jour (plus de 2 h « pleines » en double).
- Les fils d'un salon exclu ne rapportent plus d'XP (`parent_id`).
- Un rôle de palier refusé (hiérarchie) est retenté en silence à chaque montée de niveau.
- `lancer`, `terminer` et `/profil` affichent « ❌ … » en cas d'erreur.
- Podium vocal : seule la part d'une session dans les 7 derniers jours compte.
- `/profil` ne charge plus que les parties customs du membre (filtre JSONB `@>`).
- Test instable `test_activity_role.py::test_grants_cover_only_the_game_tables` stabilisé (le sel
  aléatoire de l'empreinte est retiré avant la recherche des mots interdits).

## Décisions prises pendant le code (à connaître)

- `/setup classements` détache les anciens classements des pièces sans supprimer leur ligne
  (elle porte aussi le panneau « Claim » et l'entrée d'aide).
- Le cadeau d'anniversaire n'est versé que pendant une saison (pas de spoil avant la MAJ).
- Le gain LoLdle se calcule sur les essais, pas sur les indices.
- Un palier oublié (plantage entre l'XP et le paiement) est rattrapé à la montée suivante.
- Pas de badge ni de carte souvenir en fin de saison au lot 1 : `season_results` est déjà rempli,
  l'affichage vient au lot 2.
- Un `/claim` fait le jour du lancement, avant celui-ci, n'est pas remis à zéro.

## Ressources

- Maquettes et clichés : https://claude.ai/artifact/FnRpQL7kZ876wVRm9n13Mx
- Prototypes d'images : `cliches/render*.py` (`PYTHONPATH=. uv run python docs/grande-maj/cliches/render.py <sortie>`)
- Stats réelles du serveur (lecture seule) : `stats-economie.sql`
