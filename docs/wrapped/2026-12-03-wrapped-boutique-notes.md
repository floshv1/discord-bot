# Notes de brainstorming — Wrapped 2026, boutique, floshcoin, suggestions (03/12/2026)

> Notes de travail, **pas encore un design approuvé**. Pour reprendre ailleurs : relire ce fichier,
> puis rédiger le design complet du Wrapped (étape suivante).

## Contexte et objectif

Faire vivre le serveur au quotidien (comme le LoLdle y arrive déjà). Quatre chantiers liés :

1. **Wrapped 2026** (façon Spotify/YouTube) — **en premier**, à cause de la date.
2. **Floshcoin + boutique** — donner une vraie raison de gagner des pièces.
3. **Prix des indices LoLdle** — découle du chantier 2.
4. **Suggestions** — à remettre (retirées le 22/11, commit `32a49de` ; les tables
   `suggestion_config`, `suggestions`, `suggestion_votes` existent toujours en base).

## 1. Wrapped 2026 — décisions (le propriétaire m'a laissé le « comment »)

### Données disponibles (vérifié dans les migrations)

| Donnée | Table | Depuis | Stats possibles |
|---|---|---|---|
| Messages | `audit_logs` (`event_type = 'message_sent'`, `actor_id`, `channel_id`, `created_at`) | 09/05 | nombre, salon préféré, heure de pointe, « oiseau de nuit » |
| Vocal | `voice_sessions` (`user_id`, `channel_id`, `started_at`, `ended_at`) | 09/05 | heures, plus longue session, binôme (chevauchement de sessions) |
| Floshcoins / paris | `currency_transactions`, `betting_bets`, `betting_markets` | 11/07 | plus gros gain, pire pari, solde max, nb de claims |
| Musique | `music_history` (`requester_id`, `track_title`, `track_author`, `played_at`) | 27/07 | top titres / artistes, nb lancés |
| Customs, LoLdle | `customs`, `custom_signups`, `loldle_results`, `loldle_guesses` | 22/11 | victoires, meilleure série, champion le plus deviné |

Couverture réelle : ~8 mois pour l'essentiel. À dire honnêtement dans le Wrapped (« depuis mai »).

### Approches envisagées

1. Embeds en pages (`/wrapped` + boutons) : rapide mais plat, ressemble à un `/stats`.
2. **Cartes images générées avec Pillow** (déjà utilisé par `loldle/hints.py`), façon story,
   éphémères + bouton **Partager** dans le salon. ← **retenu** (meilleur compromis effet / délai).
3. Page web animée via l'Activity : trop lourd pour fin décembre.

### Design esquissé (à détailler)

- `/wrapped` → message éphémère, une carte image à la fois, boutons ◀ ▶ 📤 Partager.
- Cartes : intro → messages → vocal → musique → floshcoins & paris → LoLdle & customs →
  **titre de l'année** (archétype : « Oiseau de nuit », « Pilier du vocal », « Parieur fou »…)
  → récap final partageable. Une carte sans données est sautée.
- Classement relatif (« top 3 % du serveur ») plutôt que des chiffres bruts seuls.
- **Récap serveur** posté dans le salon d'annonces : totaux, podiums, morceau de l'année,
  jour le plus actif.
- Sortie **vendredi 04/12 à 20 h** (décidé le 03/12), `/wrapped` disponible jusqu'à fin janvier.
- Les titres de l'année serviront ensuite à la boutique (chantier 2).
- Nouveau cog `bot/cogs/wrapped/` (service SQL d'agrégation + rendu Pillow + vues).

### Reste à trancher dans le design

- Bots exclus des stats ; possibilité de ne pas apparaître dans les podiums ? (vie privée)
- Bornes de la période (1er janvier → instant du calcul), cache des stats par membre.
- Liste exacte des archétypes et leurs règles d'attribution.
- Style visuel des cartes (couleurs, police embarquée dans l'image Docker).

## 2. Floshcoin et boutique — idées en cours (rien de décidé sauf mention)

### Constat

- Entrées : solde de départ 1000, claim quotidien 100 (`currency/service.py`).
- Sorties : paris (marge maison, frais de création), indices LoLdle.
- **Gagner au LoLdle ne rapporte rien.** Hors paris, les pièces ne servent presque à rien.

### Direction voulue par le propriétaire

Une **boutique du serveur** : titres, couleurs, privilèges, quelque chose qui donne envie
d'avoir des floshcoins.

Proposition (non validée) : modèle **mixte** — objets de base permanents + quelques objets
rares/uniques qui remettent les pièces en jeu (enchère hebdo d'un titre unique, couleur dorée
exclusive, objets saisonniers). Contrainte Discord : couleur/titre visible = rôle → le bot doit
avoir « Gérer les rôles » et son rôle au-dessus des rôles vendus.

### Liste d'items proposée (prix indicatifs, base claim = 100/jour)

- Cosmétique : couleur de base 1 500 · couleur premium 4 000 · titre dans les embeds 800 ·
  badge emoji 500 · rôle perso validé par un admin 10 000.
- Rares : titre unique de la semaine (enchère) · couleur dorée exclusive · objets saisonniers.
- LoLdle : gel de série 400 · rejouer le LoLdle d'hier 150.
- Musique / vocal / paris : morceau en tête de file 200 · salon vocal perso 24 h 300 ·
  pari sans frais 150.
- Fun : faire parler le bot 300 · statut du bot 24 h 500 · offrir pièces/items (gratuit,
  plafonné) · message épinglé 24 h 1 000.

### Indices LoLdle

- **Décidé : minimum 100 🪙** (aujourd'hui 25 / 50 / 100 dans `loldle/rules.py`, `HINTS`).
  Proposition : 100 / 150 / 250.

### Nouvelles sources de pièces (nécessaires si les indices montent)

- Récompense de victoire LoLdle (ex. 50 + bonus peu d'essais / série).
- Gain plafonné pour le temps en vocal.
- Idées du propriétaire à creuser : **un autre jeu** et/ou **un système de niveaux**.

## 3. Suggestions

À remettre ; rien de discuté au-delà. Repartir du code retiré dans `32a49de`.

## Prochaine étape

Rédiger le design complet du Wrapped (`2026-12-03-wrapped-design.md`), le faire relire,
le faire approuver, puis le plan d'implémentation. Ensuite : boutique + économie, puis suggestions.
