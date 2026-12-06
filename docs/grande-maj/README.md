# Grande mise à jour du serveur et du bot (après le Wrapped 2026)

> État du travail et prochaine étape : [`AVANCEMENT.md`](AVANCEMENT.md).

Lancée le 03/12/2026. But : faire vivre le serveur et réduire le bruit des salons.
Tout est essayé d'abord sur un **serveur de test** avec une **seconde instance du bot**
(application Discord, jeton et base séparés ; `compose.dev.yml`, `.env.dev.example`), car le bot
ne sert qu'un serveur (`GUILD_ID`). Les `/setup` sont à refaire sur le serveur de test.

## Sous-projets, dans l'ordre

| # | Sous-projet | État | Document |
|---|---|---|---|
| 1 | Salons + paris en forum + retrait de la Ligue des Champions | ✅ codé et testé (03/12), branche `feat/salons-paris-forum` (rebasée sur main) | `01-salons-paris-design.md`, `test-serveur.md` |
| 2 | Niveaux, saisons, économie, boutique | lots 1 et 2 testés (`feat/niveaux-lot1`, lancement le 01/01/2027) ; lot 3a éditions limitées testé (`feat/lot3a`, avant le 15/01) ; lot 3b demandes validées codé (`feat/lot3b`, à tester) | `02-economie-niveaux-design.md`, `02-lot*-plan.md`, `AVANCEMENT.md` |
| 3 | Mini-jeux (sources de pièces) | à faire | — |
| 4 | Retour des suggestions (forum dans 📌 Infos) | à faire | — |

## Décisions actées (03/12)

- Tous les salons sont **visibles par tout le monde** (pas de rôles d'opt-in).
- **Ligue des Champions retirée** des paris. Coupe du monde et Euro gardés (grands tournois).
  LoL (LEC, Worlds, MSI, EWC) et paris perso gardés.
- **Paris dans un salon forum** : un post par match, tag par catégorie (approche 1 retenue,
  contre « un seul salon texte » et « salon + fil par match »).
- Indices LoLdle : **100 🪙 minimum** (sous-projet 2).

### Sous-projet 2 — économie, niveaux, boutique (brainstorming du 03/12)

- **Niveaux** (XP) plutôt que des gains seulement directs. Garde-fous proposés et bien reçus :
  XP de message au plus 1 fois par minute (messages très courts et salons de bot exclus) ;
  XP vocal par minute seulement à 2 vrais membres ou plus, hors AFK et sourdine ;
  pièces à chaque palier (montant modéré, ex. niveau × 20) ; rôles aux paliers marquants
  (10, 20, 30…), seul le plus haut est gardé.
- **Courbe exponentielle** : 300 XP pour le premier niveau, **+10 % par niveau** (recommandé :
  niv. 30 ≈ 7 semaines et niv. 50 ≈ 1 an pour un membre très actif ; +15 % fait un mur dès 35).
  Rythmes réels à caler sur l'historique depuis mai (qui sert à régler, pas à donner de l'XP).
- **Remise à zéro de l'XP et des floshcoins** **au lancement de la grande MAJ** (décidé le 04/12),
  pas juste après le Wrapped. La saison 1 va du lancement jusqu'au Wrapped de décembre 2027.
  Régler ou rembourser les paris ouverts avant.
- **Saisons** : chaque année se clôt par le Wrapped, puis XP et pièces repartent à zéro.
  En plus, un **suivi global** qui ne se remet jamais à zéro (à préciser).
- **Revoir l'affichage des stats** en conséquence (saison et global).
- **Les rôles suivent le niveau global** ; la saison donne les pièces, le classement de l'année
  et un badge souvenir. Les achats de la boutique sont gardés d'une saison à l'autre.
- Maquettes (profil, boutique, classements, montée de niveau) :
  https://claude.ai/artifact/FnRpQL7kZ876wVRm9n13Mx (2e rangée = version réaliste Discord).
- **Contraintes Discord** : couleur de pseudo = rôle Discord (au-dessus des rôles de niveau) ;
  titre, cadre et badges visibles seulement sur l'image `/profil` et les classements du bot ;
  boutique en composants v2 (discord.py 2.7.1), 5 objets par page (40 éléments max par message).
- **Images (Pillow, comme le Wrapped)** validées le 04/12 : elles rendent titres et cadres visibles
  par tous. Module de dessin commun (polices, dégradés, avatars, cadres, titres) pour qu'un cadre
  acheté apparaisse partout. Texte gardé pour la boutique, les confirmations, le panneau musique,
  les cartes de paris et les inscriptions customs (contenu qui bouge ou qui porte des boutons).
  - Sous-projet 2 : profil, podiums XP et vocal, montée de niveau (paliers de rôle), aperçu avant
    achat, souvenir de saison.
  - **Sous-projet « images partout »** (proposé, découpage non encore confirmé) : équipes des
    customs, anniversaires, séries LoLdle (7/30/100 j), gros gains aux paris (seuil ~2 000).
  - Clichés : 3e et 4e rangées de la page de maquettes ; scripts de prototype dans `cliches/`
    (`PYTHONPATH=. uv run python docs/grande-maj/cliches/render.py <dossier>`, données fictives).

- **Personnalisation du profil (proposée le 04/12)** : collection de champions LoLdle (un LoLdle gagné
  débloque le splash du champion du jour comme fond de profil), succès gagnés automatiquement
  (rapportent des pièces, 3 badges affichés), section LoL (rang lol-amis, poste préféré), thème
  d'anniversaire. Boutique en plus : fonds dégradés, couleur d'accent, emplacements de badges.
- **Règle anti-spoil du Wrapped (décidée le 04/12)** : rien de ce que le Wrapped révèle n'apparaît
  en continu (morceau préféré, duo vocal, profil type, heures et salon favoris, « Top X % »,
  compteurs bruts de messages et d'heures de vocal). Le profil montre progression et objectifs.
  Le Wrapped 2027 pourra montrer succès, collection et saison.
- Stats de calage : `stats-economie.sql` (lecture seule, agrégats), à lancer sur le homeserver.

### Stats réelles (relevées le 04/12 avec `stats-economie.sql`)

- 12 à 21 membres actifs par mois, 1 000 à 2 000 messages par mois.
- Messages : 3 minutes « payantes » par jour actif en médiane (p75 6, p90 10) ; 7,6 % de messages
  très courts. Jours actifs sur 30 : médiane 10, p75 21.
- **Vocal très fort** : 14 h par semaine en médiane, p75 31 h, p90 48 h ; seulement 1,6 % du temps
  passé seul (le farm en solo n'est pas un problème aujourd'hui).
- LoLdle : ~7 joueurs par jour, 5,8 essais en moyenne, 39 % en 3 essais ou moins, 15 % avec indice ;
  record de série 13 jours.
- Floshcoins : solde médian **1 000 = le solde de départ** (l'économie est quasi inutilisée),
  max 3 818. Paris : 1 seul parieur en novembre et décembre.
- 90 jours : 204 morceaux par 6 personnes, 5 customs (14 joueurs). 16 anniversaires enregistrés.

**Calage proposé** : XP de message 20 par minute payante ; XP vocal 1 par minute jusqu'à 2 h par jour,
puis 0,5 jusqu'à 6 h, rien au-delà ; courbe 200 XP au niveau 1, +10 % par niveau. Donne un niveau 10
en ~3 semaines (médiane) / 12 jours (p75), un niveau 20 en ~3 mois / 6 semaines, et en un an
les niveaux 34 (médiane), 41 (p75), 45 (p90).

- **Mise en avant de contenu (proposée le 04/12)** : achat ~1 500, 1 par membre et par semaine ;
  formulaire (titre, lien, texte, image) → validation d'un modo dans `#staff` (pièces réservées,
  débitées à l'acceptation, rendues au refus avec motif ou après 48 h) → carte publiée par le bot,
  sans @here. Salon à trancher : `#vitrine` (proposé, dans 📌 Infos, fil par post) ou `#général`.

**Prochaine étape (sous-projet 2)** : confirmer le découpage ci-dessus, fixer la liste définitive
des objets de la boutique et leurs prix, puis écrire le design et le plan.

## Arborescence cible (proposée le 03/12, non contestée)

```
📌 Infos
├── rules
├── annonces          (+ anniversaires, + sorties comme le Wrapped)
└── suggestions       (forum : une idée = un post)
💬 Discussion
├── général · forum · salons privés (inchangés)
🎮 Jeux & Floshcoins
├── boutique          (panneau : solde, claim, achats)
├── jeux              (LoLdle + mini-jeux + activités Discord, ex-#activité)
├── paris             (forum : un match = un post, tags)
└── classements       (argent, vocal, LoLdle : tableaux épinglés)
⚔️ League
├── lol-notif · league-of-legends (customs)
🔊 Vocal
├── lobbies · tts · musique · AFK
🔒 Privée (inchangée)
```

Arborescence actuelle (03/12) : Currency (money-leaderboard + 5 salons `betting*`), League,
Salons textuels, bot (anniversaires, activité, loldle), Privée (tribunal, test-bot,
moderator-only, logs), Salons vocaux (tts, musique, voice-leaderboard, lobbies, AFK).

- `#activité` = activités Discord (Wordle, Daily Word Wheel…) → **fusionné dans `#jeux`** (03/12).

- `#classements` : d'abord les classements vocaux ; le classement Floshcoins y sera séparé du
  panneau **avec la boutique (sous-projet 2)**, puis les mini-jeux. Le classement LoLdle reste
  dans `#jeux` (il porte le bouton Jouer) (03/12, option A).
