# Grande mise à jour du serveur et du bot (après le Wrapped 2026)

Lancée le 03/12/2026. But : faire vivre le serveur et réduire le bruit des salons.
Tout est essayé d'abord sur un **serveur de test** avec une **seconde instance du bot**
(application Discord, jeton et base séparés ; `compose.dev.yml`, `.env.dev.example`), car le bot
ne sert qu'un serveur (`GUILD_ID`). Les `/setup` sont à refaire sur le serveur de test.

## Sous-projets, dans l'ordre

| # | Sous-projet | État | Document |
|---|---|---|---|
| 1 | Salons + paris en forum + retrait de la Ligue des Champions | ✅ codé et testé (03/12), branche `feat/salons-paris-forum` (rebasée sur main) | `01-salons-paris-design.md`, `test-serveur.md` |
| 2 | Économie + boutique | **brainstorming en cours** ; idées (voir `../wrapped/2026-12-03-wrapped-boutique-notes.md` § 2) | — |
| 3 | Mini-jeux (sources de pièces) | à faire | — |
| 4 | Retour des suggestions (forum dans 📌 Infos) | à faire | — |

## Décisions actées (03/12)

- Tous les salons sont **visibles par tout le monde** (pas de rôles d'opt-in).
- **Ligue des Champions retirée** des paris. Coupe du monde et Euro gardés (grands tournois).
  LoL (LEC, Worlds, MSI, EWC) et paris perso gardés.
- **Paris dans un salon forum** : un post par match, tag par catégorie (approche 1 retenue,
  contre « un seul salon texte » et « salon + fil par match »).
- Indices LoLdle : **100 🪙 minimum** (sous-projet 2).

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
