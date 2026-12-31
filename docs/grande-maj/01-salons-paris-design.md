# Sous-projet 1 — Salons et paris en forum : design

Date : 03/12/2026 · Statut : **à approuver** (relecture intégrée le 03/12) · Vue d'ensemble : `README.md`

## Intention

Moins de bruit, des salons plus faciles à comprendre. Les paris occupent aujourd'hui 5 salons
(`betting`, `betting-ldc`, `betting-lol-eu`, `betting-lol-inter`, `betting-custom`) et les
classements sont éparpillés dans trois catégories. On veut :

- les paris dans **un seul salon forum** `#paris`, un post par match, filtrable par tag,
  avec la discussion du match dans son post ;
- la **Ligue des Champions retirée** (le gros du flux : ~190 matchs par saison) ;
- tous les tableaux du bot regroupés dans `#classements`, les anniversaires dans `#annonces`,
  le LoLdle (et plus tard les mini-jeux) dans `#jeux`.

## Objectifs

1. `/setup betting` accepte un **salon forum**. Quand le salon de paris est un forum, chaque
   marché (match ou pari perso) devient un **post** du forum.
2. Retrait de la Ligue des Champions : plus de nouveaux marchés ; ceux déjà créés se règlent normalement.
3. Un guide de réorganisation des salons (quel `/setup` lancer où), testé sur le serveur de test.

## Non-objectifs

- Le bot ne crée, ne renomme et ne déplace **aucun salon** : l'admin réorganise le serveur à la
  main, le bot suit sa configuration (`/setup`).
- Pas de rôles d'opt-in : tout est visible par tout le monde (décidé le 03/12).
- Pas de changement des règles des paris (cotes mutualisées, frais, verrouillage, règlement).
- Boutique, économie, mini-jeux, suggestions : sous-projets suivants.

## Anti-objectifs

- Perdre ou bloquer de l'argent : un marché ouvert pendant la bascule doit rester pariable ou
  être remboursé, jamais orphelin.
- Un forum qui devient aussi bruyant que les 5 salons : les posts réglés doivent sortir de la
  vue par défaut (archivés).
- Casser le mode « salon texte » : le serveur de prod tourne dessus jusqu'à la bascule.

## Contraintes

- discord.py ≥ 2.4 : `ForumChannel.create_thread(name=…, embed=…, view=…, applied_tags=[…])`
  renvoie `ThreadWithMessage` ; l'id d'un post est l'id du fil, et son premier message
  (le message de départ) a le même id que le fil.
- Permissions du bot sur le forum : Voir, Envoyer des messages, **Créer des posts**, **Envoyer des
  messages dans les fils**, **Gérer les fils** (archiver, épingler), **Gérer les salons** (créer les tags).
- Un forum a au plus **20 tags**, un post au plus 5 ; un titre de post fait au plus 100 caractères.
- Un fil archivé n'est pas toujours en cache : `bot.get_channel(id)` peut renvoyer `None`, il faut
  alors `fetch_channel`.
- Existant : `betting_markets.channel_id` + `message_id` localisent la carte. Les redessins passent
  par `card_refresh_ticker` (débit limité, `edit_if_changed`) ; les quatre chemins de règlement
  passent tous par `refresh_market_message`.

## État actuel (code concerné)

- `bot/cogs/setup/cog.py` (`/setup betting`) : salon par défaut `channel: discord.TextChannel`,
  salon staff optionnel, routes par catégorie (`betting_channels` : catégorie → salon + message de tableau).
- `bot/cogs/betting/cog.py` : `poll_fixtures_now` → `channel_for(category)` → `_post_fixture` /
  `_ensure_card` (`channel.send(embed, view)`) ; `_refresh_boards` (un tableau « à venir » épinglé par
  salon routé) ; `_delete_card` ; `_purge_retired_leagues` (au démarrage : remboursement puis
  suppression des marchés des ligues abandonnées, `RETIRED_LEAGUES = ("LCK", "LFL")`).
- `bot/cogs/betting/providers/football_data.py` : `COMPETITIONS = ["WC", "EC", "CL"]` ; la colonne
  `competition` d'un marché foot contient le **nom renvoyé par l'API** (`UEFA Champions League`),
  pas le code.
- Catégories : `foot`, `lec`, `inter`, `custom` (`service.CATEGORIES`).
- Les `/setup` ne prennent **qu'un salon** chacun (vérifié à la relecture) :
  `/setup voice` ne poste que ses deux classements ; `/setup currency` met panneau, classement et
  message de bénéfices dans le même salon ; `/setup loldle` : le classement épinglé porte le bouton
  Jouer, et les grilles, le récap de minuit et le rappel de 9 h vont dans ce même salon.

## Approches considérées

1. **Forum, un post par match, tags** ← **retenue par le propriétaire (03/12)**.
2. Un seul salon texte (les 4 catégories pointées sur le même salon, cartes réglées supprimées) :
   presque sans code, mais le salon défile toujours.
3. Salon texte + un fil par match : cumule le bruit des cartes et des fils.

## Conception

### Mode forum

Le « mode forum » s'applique quand le salon de paris par défaut (`betting_config.channel_id`) est un
`discord.ForumChannel`. Dans ce mode, **les routes par catégorie sont ignorées** : tout va dans le
forum, et les tags remplacent les salons séparés. Le mode texte (comportement actuel) reste inchangé.

`/setup betting` : le paramètre `channel` accepte `TextChannel | ForumChannel`. Si c'est un forum, le bot :
- crée les tags manquants (`⚽ Foot`, `🎮 LoL EU`, `🌍 LoL Inter`, `🎲 Perso`), reconnus **par
  leur nom** (l'admin peut changer l'emoji, pas le nom) [choix Claude] ;
- supprime les anciens tableaux de catégorie (comportement existant) et vide les routes par catégorie ;
- vérifie les permissions ci-dessus et dit lesquelles manquent.

### Vie d'un marché dans le forum

| Moment | Action |
|---|---|
| Nouvelle affiche / `/bet create` | `create_thread(name=titre, embed=carte, view=boutons, applied_tags=[tag])` ; `channel_id` = id du fil, `message_id` = id du message de départ |
| Cotes qui bougent, verrouillage | édition du message de départ (chemin actuel) |
| Règlement / annulation | dernière édition de la carte (via `refresh_market_message`), puis **archivage** du post (`archived=True`, `locked=False` : un message le fait revenir) [choix Claude] |
| Carte supprimée à la main (`_ensure_card`) | nouveau post, comme aujourd'hui un nouveau message |
| Ligue retirée (`_purge_retired_leagues`, LCK/LFL) | remboursement puis **suppression** du post |

Titre du post [choix Claude] : `{domicile} vs {extérieur} · {jj/mm HH:MM}` pour un match,
`{question}` tronquée à 100 caractères pour un pari perso. Pas d'emoji dans le titre (le tag le porte).

### Tableau « à venir »

En mode forum, un **post épinglé** `📅 Programme des paris` remplace les tableaux par salon : les
prochains marchés ouverts de toutes les catégories, groupés par tag, chacun avec un lien vers son
post. Son id est stocké comme tableau de la route `default` (une seule ligne) [choix Claude] ;
`_refresh_boards` ne doit pas traiter `default` comme une catégorie. Rafraîchi comme aujourd'hui.

### Retrait de la Ligue des Champions

- `football_data.COMPETITIONS = ["WC", "EC"]`, et retrait de l'entrée `"CL"` de
  `_FOOTBALL_COMPETITION_LABELS` : elle ne sert qu'au tableau « à venir », et
  `test_betting_routing.py` exige que les deux listes correspondent.
- **Pas de purge** [choix Claude, après relecture] : comme pour la Ligue 1 (voir le commentaire de
  `football_data.py`), les marchés déjà créés se règlent normalement, leurs résultats étant lus par
  identifiant de match. Rembourser un marché verrouillé dont le match vient de finir annulerait les
  gains de vrais gagnants.

### Bascule du serveur de prod

1. Déployer le code (mode texte inchangé : la prod ne bouge pas).
2. Plus aucun nouveau marché de Ligue des Champions ; les existants se règlent seuls.
3. L'admin crée le forum `#paris`, puis `/setup betting salon:#paris`.
4. Les marchés ouverts dans les anciens salons **y restent jusqu'au règlement** ; tout nouveau
   marché part dans le forum. Après quelques jours sans marché ouvert, les anciens salons peuvent
   être archivés ou supprimés à la main. Si un ancien salon disparaît avant, `_ensure_card` reposte
   la carte dans le forum : sans risque pour l'argent, accepté [choix Claude], pas d'outil de suivi.

### Guide des salons (sans code)

| Contenu | Salon cible | Commande |
|---|---|---|
| Classements vocaux | `#classements` | `/setup voice` |
| LoLdle (bouton Jouer, classement, grilles) | `#jeux` | `/setup loldle` |
| Activités Discord (Wordle, Daily Word Wheel…) | `#jeux` (fusion avec `#activité`) | rien : réglage Discord |
| Anniversaires | `#annonces` | `/setup birthday` + `/setup announce` |
| Paris | `#paris` (forum) | `/setup betting` |
| Customs | `#league-of-legends` | `/setup customs` |
| Panneau + classement Floshcoins | `#boutique` en attendant | `/setup currency` — le classement passera dans `#classements` avec la boutique (sous-projet 2, décidé le 03/12) |

Le guide part dans `docs/grande-maj/guide-salons.md`, écrit après vérification sur le serveur de test.

## Tests attendus

- `/setup betting` avec un forum : tags créés si absents, réutilisés si présents, routes vidées.
- Publication en mode forum : `create_thread` avec le bon tag, ids stockés (fil / message de départ).
- Règlement en mode forum : édition puis archivage du fil ; fil archivé hors cache → `fetch_channel`.
- Purge LCK/LFL en mode forum : remboursement, post supprimé.
- Ligue des Champions plus listée ; libellés et compétitions cohérents (`test_betting_routing.py`).
- Mode texte : les tests existants restent verts tels quels.

## Laissé au builder

- Formulation exacte des messages et du post de programme.
- Gestion du débit si beaucoup de posts sont créés d'un coup (création séquentielle suffisante à ce volume).
- Réglage du tri et de la disposition par défaut du forum (à la main par l'admin, ou par le bot si possible).
