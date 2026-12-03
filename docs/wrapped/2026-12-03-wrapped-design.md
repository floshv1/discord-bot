# Wrapped 2026 — design

Date : 03/12/2026 · Statut : **à approuver** (questions du relecteur tranchées le 03/12) · Notes d'origine :
`2026-12-03-wrapped-boutique-notes.md`

## Intention

Offrir à chaque membre un « Wrapped » de son année sur le serveur, comme Spotify ou YouTube :
un moment personnel, un peu flatteur, qu'on a envie de **montrer** aux autres. Le but de fond est
de faire vivre le serveur : le partage dans le salon crée des réactions et des discussions,
et le récap du serveur rappelle tout ce qui s'y est passé dans l'année.

Le propriétaire a délégué le « comment » ; toutes les décisions ci-dessous marquées
**[choix Claude]** sont donc corrigeables.

## Objectifs

- `/wrapped` : chaque membre fait défiler **ses** cartes illustrées, en privé (éphémère).
- Un bouton **Partager** poste la carte affichée dans le salon, publiquement.
- Un **récap du serveur** est publié automatiquement à la sortie.
- Un **titre de l'année** (archétype) par membre, réutilisable plus tard par la boutique.

## Non-objectifs

- Pas de page web ni d'animation (l'Activity Discord est écartée : trop lourde pour le délai).
- Pas de gain de floshcoins ni d'item de boutique lié au Wrapped (chantier suivant).
- Pas de stats sur le *contenu* des messages (mots les plus utilisés, etc.) : on compte, on ne lit pas.
- Pas de Wrapped pour les autres serveurs : le bot est mono-serveur (`config.guild_id`).

## Anti-objectifs (échec même si ça « marche »)

- Un membre peu actif qui se sent humilié : aucune carte ne doit dire « tu es dernier ».
  Les classements relatifs ne s'affichent que s'ils sont flatteurs (top 50 % ou mieux),
  sinon on montre le chiffre seul.
- Exposer quelqu'un sans son geste : la vue perso est éphémère ; rien n'est public sauf via
  **Partager** (fait par l'intéressé) et le récap serveur (podiums, voir Vie privée).
- Des chiffres faux ou incohérents d'un appel à l'autre (voir Instantané figé).
- Le bot ralenti ou figé par des requêtes lourdes au moment où tout le monde lance la commande.

## Contraintes

- **Date** : sortie le **vendredi 04/12/2026 au soir** (décision du propriétaire, le 03/12),
  à **20 h (Europe/Paris)** [choix Claude pour l'heure], comme Spotify qui sort début décembre.
  `/wrapped` reste disponible jusqu'au **31/01/2027 23 h 59**. En dehors, la commande répond
  poliment (« arrive vendredi à 20 h » / « Wrapped 2026 terminé »). Heure de sortie et fin de
  disponibilité en constantes, faciles à décaler.
- **Délai : un jour.** Tout ce qui n'est pas indispensable à la sortie peut être coupé
  (voir Priorités).
- Pile existante : discord.py ≥ 2.4, asyncpg, Pillow ≥ 11, police DejaVu déjà installée dans
  l'image (`fonts-dejavu-core`, contient `DejaVuSans.ttf` et `DejaVuSans-Bold.ttf`).
  Pas de nouvelle dépendance.
- Pattern des cogs : `cog.py` (Discord), `service.py` (SQL), rendu Pillow pur et testable au
  pixel (comme `loldle/images.py`), règles pures testables par valeur (comme `loldle/rules.py`).
- Migrations SQL numérotées dans `bot/db/migrations/` (prochaine : `035_…`).
- Déploiement par Komodo après merge (le propriétaire commite et pousse).

## Données et couverture réelle

Période : du **01/01/2026 00:00** à l'**instant de l'instantané** (04/12 20 h), heure de Paris.

| Carte | Source | Depuis | Remarque |
|---|---|---|---|
| Messages | `audit_logs`, `event_type='message_sent'`, `actor_id`, `channel_id`, `created_at` | 09/05 | bots déjà exclus à l'écriture ; salons ignorés du module logs absents |
| Vocal | `voice_sessions` | 09/05 | `ended_at` NULL → borner à l'instantané ; bots déjà exclus à l'écriture. **Sessions gonflées** : au démarrage, `_initial_sync` ferme les sessions ouvertes à `NOW()`, une panne gonfle donc la durée. [choix Claude] chaque session est **plafonnée à 12 h** dans tous les calculs (total, plus longue session, binôme, podium) |
| Floshcoins & paris | `currency_transactions` (`reason`, `amount`, `balance_after`), `betting_bets` (`amount`, `payout`) | 11/07 | `user_id = 0` = la maison, à exclure |
| Musique | `music_history` (`requester_id`, `track_title`, `track_author`) | voir ci-dessous | |
| LoLdle | `loldle_results`, `loldle_guesses` | 22/11 | |
| Customs | `customs.organiser_id`, `custom_games.teams` | 22/11 | [choix Claude] « joué » = présent dans une équipe d'un custom `done` ; « organisé » = `organiser_id` d'un custom `done` ; annulés ignorés |

**Musique** : `music_history` était tronquée aux 200 derniers morceaux (`HISTORY_KEEP`).
Correctif prêt le 03/12 (branche `fix/historique-musique-complet`) : plus de troncature, pour les
prochains Wrapped. Pour celui de 2026, seuls les ~200 derniers morceaux existent. La carte Musique affiche honnêtement
« depuis le <date du plus ancien morceau> ». Si un membre a moins de 5 morceaux, la carte est sautée.

Chaque carte affiche discrètement sa période réelle (« depuis mai », « depuis fin novembre »).

## Approches considérées

1. **Embeds en pages** : rapide, mais plat ; ressemble à une commande de stats, pas à un événement.
2. **Cartes images Pillow, éphémères, avec Partager** — **retenue** [choix Claude, délégué] :
   bon effet visuel, partage natif dans Discord, savoir-faire déjà présent (LoLdle).
3. **Page web animée (Activity)** : le plus spectaculaire, trop lourd pour fin décembre.

## Conception

### Instantané figé [choix Claude]

À l'heure de sortie, une tâche calcule les stats de **tous** les membres en une passe
(requêtes agrégées `GROUP BY user_id`) et les enregistre dans une table :

```sql
CREATE TABLE wrapped_stats (
    guild_id   BIGINT NOT NULL,
    year       INT NOT NULL,
    user_id    BIGINT NOT NULL,
    stats      JSONB NOT NULL,     -- chiffres bruts + rangs/percentiles + archétype
    PRIMARY KEY (guild_id, year, user_id)
);
CREATE TABLE wrapped_runs (
    guild_id    BIGINT NOT NULL,
    year        INT NOT NULL,
    period_end  TIMESTAMPTZ NOT NULL,  -- borne de fin des stats (04/12 20 h), gardée au recalcul
    computed_at TIMESTAMPTZ NOT NULL,
    recap_message_id BIGINT,       -- récap serveur posté (idempotence)
    PRIMARY KEY (guild_id, year)
);
```

Pourquoi : chiffres stables entre deux appels, percentiles cohérents, `/wrapped` instantané
(une lecture + rendu), aucune requête lourde au moment du rush.

Population : les comptes **non bots encore membres du serveur** à l'instantané, ayant au moins
une donnée dans l'année. [choix Claude] Une fois l'instantané fait, la ligne d'un membre reste
consultable même s'il quitte puis revient sur le serveur ; elle sert seulement à ses propres cartes. Un membre arrivé après l'instantané n'a pas de Wrapped
(message : « tu es arrivé après le bilan, rendez-vous l'an prochain »).

La tâche tourne avec `tasks.loop(minutes=1)` : si l'heure de sortie est passée et qu'aucun
`wrapped_runs` n'existe pour l'année, elle calcule, enregistre, puis poste le récap serveur.
Redémarrage du bot = reprise sans doublon.

### Commandes

- `/wrapped` — tout membre, dans la fenêtre de disponibilité. Réponse éphémère.
- `/wrapped-admin apercu [membre]` — admin, **à tout moment** : calcule à la volée (sans
  enregistrer) et affiche les cartes, pour tester avant la sortie. **Décidé (03/12)** : un admin
  peut voir les cartes de n'importe quel membre (ces données sont déjà visibles au dashboard).
- `/wrapped-admin recalculer` — admin : refait l'instantané (en cas de bug corrigé après la sortie).
  [choix Claude] Il garde la **borne de fin d'origine** (stockée dans `wrapped_runs.period_end`),
  remplace toutes les lignes de `wrapped_stats` de l'année, vide le cache d'images, et ne
  reposte **pas** le récap (c'est `publier-recap` qui le fait, en éditant le message existant
  s'il est encore là). La population est recalculée avec les membres présents au moment du recalcul.
- `/wrapped-admin publier-recap` — admin : (re)poste le récap serveur si besoin.

Les commandes admin suivent la même vérification de permission que les autres commandes
d'admin du bot.

### Les cartes (ordre)

Format : **1080 × 1350 px** (4:5, lisible sur mobile dans Discord), PNG, fond en dégradé
d'une couleur propre à chaque carte, gros chiffre central, une ou deux lignes de contexte,
pied « Wrapped 2026 · <nom du serveur> · n / N ». Avatar du membre sur l'intro et le récap.

1. **Intro** — « Ton 2026 sur <serveur> », avatar, pseudo.
2. **Messages** — total ; salon préféré (nom du salon) ; heure de pointe ; rang flatteur.
3. **Vocal** — heures totales ; plus longue session ; **binôme** (membre avec le plus de temps
   passé dans le même salon en même temps, et ce temps). Binôme affiché seulement si ≥ 1 h.
   **Décidé (03/12)** : le binôme reste sur la carte, y compris partagée (serveur entre amis,
   mention sans notification).
4. **Musique** — morceaux lancés ; top 3 titres ; artiste préféré.
5. **Floshcoins & paris** — solde le plus haut atteint (`balance_after`) ; nombre de paris ;
   plus gros gain (`payout - amount` max) ; pire pari (perte max) ; jours de claim.
6. **LoLdle & customs** — victoires, meilleure série, moyenne d'essais, champion trouvé le plus
   vite ; customs joués / organisés.
7. **Titre de l'année** — l'archétype, en grand, avec sa phrase.
8. **Récap** — une grille de 4 à 6 chiffres clés + le titre : c'est la carte faite pour être partagée.

Une carte sans données suffisantes est **sautée** ; la numérotation `n / N` suit les cartes
réellement affichées. Un membre sans aucune donnée voit un message, pas de cartes vides.

### Rang « flatteur » [choix Claude]

Percentile calculé dans la population de l'instantané. Affiché comme « Top X % du serveur »
seulement si X ≤ 50 ; « 1er du serveur » si premier ; sinon rien.

### Titres de l'année (archétypes) [choix Claude]

Pour chaque dimension, le percentile du membre ; on retient la dimension où il est **le plus
haut** (égalité → ordre de la liste). Il faut un minimum d'activité dans la dimension.

| Titre | Dimension | Minimum |
|---|---|---|
| 🎙️ Pilier du vocal | heures de vocal | 10 h |
| 💬 Moulin à paroles | nombre de messages | 200 |
| 🦉 Oiseau de nuit | part des messages entre 0 h et 5 h | 50 messages, part ≥ 20 % |
| 🎧 DJ du serveur | morceaux lancés | 20 |
| 🎲 Parieur fou | nombre de paris | 10 |
| 💰 Main en or | gain net aux paris | net > 0 |
| 🔮 Devin | victoires LoLdle | 5 |
| 🛠️ Organisateur | customs organisés | 1 |
| 👻 Discret mais présent | (par défaut) | — |

Chaque titre a une phrase courte (« Tu as passé plus de temps en vocal que 92 % du serveur »).
Les titres sont des constantes en code (`rules.py`), réutilisables par la boutique.

### Partager

Le bouton poste **la carte affichée** dans le salon où `/wrapped` a été lancé, avec
« <mention du membre> partage son Wrapped 2026 » (mention sans ping :
`AllowedMentions.none()`). Limite : un partage par membre toutes les 2 minutes [choix Claude],
pour éviter l'inondation. Si le bot ne peut pas écrire dans le salon, message éphémère d'erreur.

### Navigation

Vue éphémère avec ◀ ▶ 📤. La vue expire après 15 minutes ; relancer `/wrapped` suffit.
Les images sont rendues à la demande (`asyncio.to_thread`) et mises en cache mémoire
(LRU, clé `(user_id, carte)`), car le rendu est déterministe à partir de l'instantané.

### Récap du serveur

Posté à l'instantané dans le salon d'annonces (`announce_config`) [choix Claude], **sans ping**
(un admin peut annoncer à la main). Absence de salon configuré → log d'avertissement et
`/wrapped-admin publier-recap` pour le faire plus tard.

Contenu : une ou deux images + un court texte :
- totaux : messages, heures de vocal, morceaux, paris, parties de LoLdle ;
- podiums top 3 : vocal, messages, LoLdle ;
- morceau et artiste de l'année, jour le plus actif, salon le plus actif ;
- invitation : « Lance `/wrapped` pour découvrir le tien ».

### Vie privée [choix Claude]

- Les vues perso sont éphémères ; rien n'est publié sans le geste du membre.
- Les podiums publics reprennent des catégories déjà publiques sur le serveur (le classement
  vocal et les classements LoLdle/floshcoins existent déjà). Pas de podium « Oiseau de nuit »
  ni de pertes aux paris dans le récap public.
- Pas d'option de retrait en v1 : serveur entre amis, et les données sont déjà visibles.
  À ajouter si quelqu'un le demande.
- L'instantané ne contient que des chiffres agrégés, jamais de contenu de message.

## Priorités (sortie en un jour)

1. **Indispensable** : instantané + `/wrapped` avec cartes Intro, Messages, Vocal, Titre, Récap ;
   Partager ; `apercu` admin ; tâche de sortie.
2. **Si le temps le permet, dans l'ordre** : cartes Musique, Floshcoins & paris, LoLdle & customs
   (sautées automatiquement si absentes) ; récap serveur ; `recalculer`, `publier-recap`.
3. Ce qui manque à la sortie peut arriver par un redéploiement pendant la fenêtre (recalcul).

## Organisation du code (indicative)

```
bot/cogs/wrapped/
  rules.py     # période, percentiles, rang flatteur, archétypes — pur, testé par valeur
  service.py   # requêtes d'agrégation, instantané, lecture
  cards.py     # rendu Pillow — pur, testé au pixel/dimensions
  views.py     # navigation + Partager
  cog.py       # commandes, tâche de sortie, récap serveur
bot/db/migrations/035_wrapped.sql
```

Changement séparé et prioritaire : `bot/cogs/music/service.py`, arrêt de la troncature de
`music_history` (garder `get_history` limité à l'affichage).

## Tests attendus

- Règles : percentiles, rang flatteur (seuil 50 %), choix d'archétype (égalités, minimums).
- Service : agrégations sur une base de test (sessions vocales ouvertes, bots exclus, maison
  exclue, chevauchement pour le binôme, bornes de l'année et fuseau Paris).
- Rendu : chaque carte se rend sans erreur avec des valeurs extrêmes (0, très grands nombres,
  pseudos longs ou en emoji, avatar absent).
- Cog : idempotence de la tâche de sortie (pas de double récap après redémarrage),
  fenêtre de disponibilité.

## Laissé au builder

- Palette exacte, mise en page fine des cartes, tailles de police.
- Formulation des phrases (en français, ton léger, tutoiement).
- Détails SQL (index éventuels si `audit_logs` est volumineux — mesurer d'abord).
- Gestion des emoji dans les pseudos (DejaVu ne les affiche pas : remplacer ou retirer).
