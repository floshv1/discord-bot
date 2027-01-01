# Tester sur le serveur de test

Le bot ne sert qu'un serveur (`GUILD_ID`) : on teste avec une **seconde instance**, sa propre
application Discord et sa propre base, sans toucher à la prod. Tout tourne sur ton PC
(Docker Desktop), à partir du code local.

## 1. Une fois : le bot de test

1. <https://discord.com/developers/applications> → **New Application** (« Flosh Bot TEST »).
2. Onglet **Bot** → **Reset Token** → copie le jeton (il ne sert qu'au test, jamais à la prod).
3. Même onglet, **Privileged Gateway Intents** : coche **Server Members** et **Message Content**.
4. Onglet **OAuth2 → URL Generator** : scopes `bot` + `applications.commands`, permission
   **Administrator** (c'est le serveur de test, ça évite de chasser les droits), ouvre l'URL et
   invite le bot sur le serveur de test.
5. Dans Discord : Paramètres → Avancés → **Mode développeur**, pour copier les identifiants
   (clic droit → Copier l'identifiant).

## 2. Une fois : les salons du serveur de test

Reproduis l'arborescence cible, au moins :
`#logs`, `#staff` (texte, privé), `#boutique`, `#classements`, `#jeux`, `#annonces` et
**`#paris` en salon Forum** (Créer un salon → Forum).

## 3. Lancer le bot de test

```bash
cd services/discord-bot                # sur la branche à tester
cp .env.dev.example .env.dev           # si tu n'en as pas déjà un
# remplis : DISCORD_TOKEN (bot de test), GUILD_ID (serveur de test), LOG_CHANNEL_ID (#logs)
# facultatif : PANDASCORE_API_KEY pour de vrais matchs LoL (peu de matchs en décembre)
docker compose -f compose.dev.yml --env-file .env.dev up --build
```

Arrêt : `docker compose -f compose.dev.yml --env-file .env.dev down` (ajoute `-v` pour repartir
d'une base vide). Le `.env.dev` n'est pas versionné : n'y mets que le jeton du bot de test.

Pour tester une autre branche : `git switch <branche>`, puis relance la stack avec `--build`
(même `.env.dev`, même base ; `-v` au `down` pour l'effacer).

### lol-amis de test (pour les customs)

Sur une **copie** de la base : sinon les fausses parties entrent dans les vraies stats. Dans un PowerShell à part, à
laisser ouvert :

```powershell
cd D:\Coding\team-generator\lol-amis
Copy-Item data\lol-amis.sqlite $env:TEMP\lol-amis-test.sqlite
$env:LOLAMIS_DB = "$env:TEMP\lol-amis-test.sqlite"
$env:LOLAMIS_EXTRA_HOSTS = "host.docker.internal"
.venv\Scripts\python.exe -m uvicorn backend.app:create_app --factory --host 127.0.0.1 --port 8011
```

Dans `.env.dev` : `LOLAMIS_URL=http://host.docker.internal:8011`, puis relancer le bot de test et faire
`/setup customs`.

## 4. Scénario — sous-projet 1 (paris en forum)

| # | Action | Attendu |
|---|---|---|
| 1 | `/setup currency salon:#boutique` | panneau posté, portefeuilles créés (1000 🪙) |
| 2 | `/setup betting salon:#paris staff_channel:#staff` | réponse « forum : un post par match » ; tags **Foot, LoL EU, LoL Inter, Perso** créés ; post épinglé **📅 Programme des paris** |
| 3 | `/bet create question:Test ? option_a:Oui option_b:Non closes_in_hours:1` | un **post** « Test ? » avec le tag **Perso**, carte et boutons dedans |
| 4 | Parier avec les boutons (avec un 2e compte si possible) | la carte se met à jour dans le post ; on peut discuter dans le post |
| 5 | `/bet resolve` sur ce pari | carte finale, MP aux parieurs, récap dans `#staff`, puis le post **disparaît de la liste** (archivé) |
| 6 | Ouvrir les posts archivés du forum, écrire dans le post | le post revient dans la liste |
| 7 | `/bet create` puis `/bet cancel` | remboursement, post archivé |
| 8 | Supprimer un post de pari ouvert à la main, puis relancer `/setup betting salon:#paris` | le post est recréé (mêmes mises) |
| 9 | Retirer au bot « Gérer les salons » sur `#paris`, relancer `/setup betting` | la réponse liste la permission manquante |
| 10 | Avec `PANDASCORE_API_KEY` : relancer `/setup betting` | les matchs LEC/Worlds à venir deviennent des posts tagués, et le Programme les liste |
| 11 | Non-régression : `/setup betting salon:#un-salon-texte` puis `/bet create` | la carte est un message dans le salon texte, comme avant |
| 12 | Vérifier qu'aucun pari foot « Ligue des Champions » n'apparaît (avec `FOOTBALL_DATA_API_KEY`) | seuls Coupe du monde / Euro sont suivis |

Note ce qui coince (capture + heure) : on corrige avant la bascule de la prod.

## 4 bis. Scénario — sous-projet 2, lot 1 (niveaux, saisons, classements)

Branche `feat/niveaux-lot1`. Il faut deux comptes (le tien et un second) et un salon vocal.
Attention : `/saison-admin lancer` **remet toutes les pièces à zéro** sur ce serveur (base de test).

| # | Action | Attendu |
|---|---|---|
| 1 | `/setup niveaux salon:#niveaux salons_exclus:#bot` | rôles « Niveau 10 » … « Niveau 100 » créés (pas en double si relancé) ; avertissement si le rôle du bot est en dessous |
| 2 | `/setup classements salon:#classements` | 3 messages : podium des niveaux, podium vocal, tops texte avec le bouton **Ma position** ; l'ancien classement des pièces ne bouge plus, le panneau « Claim » marche toujours |
| 3 | Écrire un message **avant** la saison, puis `/profil` | aucune XP ; `/profil` répond en privé « Les niveaux démarrent avec la grande mise à jour. » |
| 4 | Ouvrir un pari (`/bet create`), puis `/saison-admin lancer` → Confirmer | refus : « Des paris sont encore ouverts… » ; rien n'a changé |
| 5 | Annuler le pari, relancer `/saison-admin lancer` → Confirmer | « Saison lancée » ; `/balance` = 0 ; `/saison-admin statut` affiche la saison 1 ; relancer → refus « déjà en cours » ; `#classements` et le classement des pièces sont redessinés tout de suite |
| 6 | Écrire « ok », puis une vraie phrase, puis une 2e phrase dans la minute | seule la 1re vraie phrase rapporte (20 XP) ; rien dans `#bot` |
| 7 | Deux comptes en vocal (non sourds) pendant 3 minutes, puis un seul | ~1 XP par minute chacun à deux ; plus rien seul, ni dans le salon AFK |
| 8 | `/xp-admin ajouter membre:toi montant:5000 motif:test` | plusieurs niveaux passés : une seule annonce, la **carte image** « Niveau global 10 » et le rôle « Niveau 10 » ; pièces = somme des paliers (20 × niveau) |
| 9 | Relancer la même commande avec `montant:1` | aucun palier repayé (l'historique des pièces ne montre chaque `level_reward` qu'une fois) |
| 10 | `/xp-admin retirer … montant:999999` | XP à 0, jamais négative |
| 11 | Gagner le LoLdle du jour | +150 / 100 / 50 pièces selon les essais (+10 par jour de série) ; une seule fois même après un redémarrage |
| 12 | Enregistrer ton anniversaire au jour même (`/birthday set`), attendre minuit | vœux avec « +500 pièces », versées une fois |
| 13 | `/profil` et `/profil membre:@second` | carte image visible de toi seul : niveaux, rang, barre d'XP ; section LoL seulement pour un membre lié à lol-amis |
| 14 | Bouton **Ma position** | « Tu es Ne en saison (X XP), à Y XP de … » ou « pas encore d'XP » |
| 15 | Redémarrer le bot en plein vocal à deux | les minutes déjà comptées ne sont pas rejouées (le palier des 2 h continue où il en était) |
| 16 | Supprimer un des messages de `#classements`, attendre l'heure suivante | il est recréé |

## 4 ter. Scénario — sous-projet 2, lot 2 (boutique, cabine, gel, dons, collection, succès)

Branche `feat/boutique-lot2` (contient le lot 1). Deux comptes, une saison lancée (§ 4 bis, n° 5).
Le volume `bot_data` (`/app/data`) garde les splash arts : `docker compose` le crée tout seul.

| # | Action | Attendu |
|---|---|---|
| 1 | `/setup boutique` | 12 rôles « Couleur · … » juste sous le rôle du bot, au-dessus des rôles « Niveau » ; relancé : pas de doublon |
| 2 | Se créditer 10 000 🪙 (`/currency give` ou `/xp-admin ajouter` pour monter de niveaux) | `/balance` le montre |
| 3 | `/boutique` | catégorie Couleurs, 5 objets, boutons de prix ; grisés si le solde ne suffit pas ; ◀ ▶ changent de page |
| 4 | **Cabine d'essayage** : choisir un fond, un cadre, un titre | aucun débit ; le résumé liste « À acheter » et le total |
| 5 | Regarder l'aperçu après chaque choix | la carte `/profil` habillée se met à jour seule, 3 s au plus entre deux dessins |
| 6 | Ajouter une couleur, **Acheter le tout et appliquer** | un seul débit du total ; le pseudo prend la couleur ; `/profil` montre fond, cadre, titre |
| 7 | Double clic rapide sur **Acheter le tout** | un seul achat (le 2e voit « déjà à toi » ou ne débite rien) |
| 8 | **Offrir…** un cadre au second compte | débit chez toi, MP « … t'a offert … » chez lui ; il le voit dans `/profil-modifier` |
| 9 | `/profil-modifier` (second compte) | seuls les objets possédés ; menu **Badges** une fois un succès débloqué |
| 10 | Acheter un **gel de série**, gagner le LoLdle, sauter un jour (horloge du serveur de test), attendre minuit passé | MP « 🧊 Ton gel a sauvé ta série… » ; la série continue, aucune pièce pour le jour gelé ; le gel est consommé |
| 11 | Acheter un indice LoLdle | 100 / 150 / 200 🪙 |
| 12 | `/donner membre:@second montant:500` puis `montant:5000` | 1er : message public « … a donné 500 🪙 … (taxe 25 🪙) » ; 2e : refus, reste 4 500 aujourd'hui |
| 13 | Gagner le LoLdle, `/profil` → **Collection** | « 1 / 17x champions » (en or si ≤ 3 essais) |
| 14 | Après le 1er achat | MP « 🏆 Succès débloqué : Premier achat (+100 🪙) » ; **Succès** sous `/profil` : « 1 / 25 débloqués », Couche-tard et Fidèle en « ??? » |
| 15 | `/boutique-admin rembourser membre:@second objet:frame:…` | l'objet disparaît de son profil, le prix est recrédité |
| 16 | Redémarrer le bot avec une cabine ouverte, cliquer dedans | « Échec de l'interaction » de Discord, rien n'est débité ; `/boutique` repart normalement |

## 4 quater. Scénario — avant le lancement, puis lancement programmé

Vérifie que la prod ne change pas tant que la saison n'est pas ouverte, puis le lancement automatique.
Il faut une base **sans saison** : `docker compose -f compose.dev.yml --env-file .env.dev down -v`
(efface la base de test), puis `up --build`.

| # | Action | Attendu |
|---|---|---|
| 1 | `/setup currency`, `/setup betting`, `/setup niveaux`, `/setup boutique` | comme avant ; le panneau des pièces dit « starts with **1,000** » |
| 2 | `/setup classements salon:#classements` | « enregistrés… publiés au lancement » ; rien n'est posté, l'ancien classement des pièces continue |
| 3 | `/balance` avec un compte neuf | 1 000 🪙 (ancienne économie) |
| 4 | `/loldle`, 3 essais, regarder les boutons d'indice | 25 / 50 / 100 🪙 |
| 5 | `/boutique`, `/profil-modifier`, `/donner`, `/profil` | « … ouvre avec la grande mise à jour » / « Les niveaux démarrent… », rien n'est débité |
| 6 | `/help` | pas de section Niveaux, Boutique ni Classements |
| 7 | Écrire, aller en vocal à deux | aucune XP, aucun MP de succès |
| 8 | Ouvrir un pari (`/bet create`), miser avec le 2e compte | comme avant |
| 9 | `/saison-admin programmer date:<aujourd'hui> heure:<dans 3 min>` puis `/saison-admin statut` | « ⏰ Saison 1 programmée le … » ; le statut affiche la date |
| 10 | `/saison-admin deprogrammer`, puis reprogrammer dans 3 min | « Lancement du … annulé », puis reprogrammé |
| 11 | Attendre l'heure (le bot vérifie chaque minute) | le pari est **annulé et remboursé** (MP + récap staff), puis toutes les pièces à 0, `#classements` publié, le panneau des pièces change de texte, message « 🎉 La saison 1 commence ! » dans `#niveaux` |
| 12 | Après le lancement | `/help` montre Niveaux, Boutique, Classements ; indices à 100 / 150 / 200 ; `/boutique` ouverte ; `/saison-admin statut` : saison 1 |

## 4 quinquies. Retours du 05/12 — titres partout et vitrine

| # | Action | Attendu |
|---|---|---|
| 1 | Acheter un titre et un cadre (cabine), les porter | — |
| 2 | Attendre la mise à jour de `#classements` (ou relancer `/setup classements`) | podium : cadre et titre sous le pseudo ; les valeurs longues (« niv. 12 · 12,345 XP ») restent dans leur marche ; message texte : « **Pseudo · Titre** » |
| 3 | `/xp-admin ajouter` jusqu'à changer de palier de rôle | carte de niveau avec le cadre et le titre (doré sous le pseudo) |
| 4 | `/loldle` et jouer | l'image de la partie montre le titre à côté du pseudo ; le récap du lendemain (ou forcer le jour) aussi |
| 5 | `/setup boutique salon:#boutique` **avant** le lancement | vitrine « La boutique ouvre le … » (date programmée), boutons qui répondent « ouvre avec la grande mise à jour » |
| 6 | `/saison-admin programmer` puis `deprogrammer` | la date de la vitrine suit |
| 7 | Au lancement | la vitrine devient l'image du catalogue ; « Ouvrir la boutique » ouvre `/boutique` en privé, « Modifier mon profil » la cabine |

## 4 sexies. Scénario — lot 3a (éditions limitées)

Il faut : une saison ouverte (`/saison-admin lancer` sur le serveur de test), un salon d'annonce des
niveaux (`/setup niveaux`), la vitrine (`/setup boutique salon:#boutique`), et deux comptes **A** et
**B** avec au moins 6 000 pièces chacun.

Pour ouvrir l'édition aujourd'hui, **décaler à la main** ses dates dans `bot/cogs/shop/catalog.py`
(ligne `"lol2027": Edition(...)`) — **pas de `git checkout`** sur ce fichier tant que le lot 3a n'est
pas commité, il effacerait tout le code des éditions.

| # | Action | Attendu |
|---|---|---|
| 1 | Mettre `dt.date(2026, 12, 1), dt.date(2026, 12, 31)` (une fenêtre qui contient aujourd'hui), relancer le bot de test | au démarrage : annonce « ⏳ **Édition limitée : Nouvelle saison LoL 2027** … jusqu'au 31/12 » dans le salon d'annonce ; vitrine redessinée avec le bandeau en haut (cadre, fond, titre et prix) |
| 2 | Relancer encore une fois le bot | **pas** de seconde annonce ; le bandeau reste |
| 3 | A : `/boutique` | première catégorie du menu « ⏳ Édition limitée · jusqu'au 31/12 » : cadre 3 500, fond 2 000, titre 1 500, pack 6 000 ; les pièces apparaissent aussi dans la cabine d'essayage |
| 4 | A achète le pack | 6 000 débités ; dans `/profil-modifier`, le cadre, le fond et le titre sont portables ; les boutons des pièces seules affichent « Possédé » |
| 4 bis | A porte les trois pièces (`/profil-modifier`), puis `/profil` ; gagner un palier (`/xp-admin`) ; regarder `#classements` | profil : fond « Feu d'artifice » (feux d'artifice sur une ville), contour en **flammes** qui ne touche pas le pseudo, titre « Saison 2027 » ; carte de niveau et podium : le contour en flammes, avatar à la même hauteur que les autres ; le bandeau de la vitrine montre la scène et les flammes |
| 5 | B achète le titre seul, puis essaie le pack | le pack est refusé (« déjà ») : B complète à l'unité |
| 6 | Remettre la fin à hier (`dt.date(2026, 12, 1), dt.date(<hier>)`), relancer | plus de catégorie d'édition ni de pièces d'édition dans la boutique ; bandeau retiré de la vitrine ; A et B portent toujours ce qu'ils ont acheté, et le voient dans `/profil-modifier` ; un compte sans pièce ne les voit plus dans la cabine |
| 7 | Remettre les vraies dates `dt.date(2027, 1, 15), dt.date(2027, 1, 29)` | `git diff bot/cogs/shop/catalog.py` ne doit plus montrer de dates de test |

Base de test : l'annonce est mémorisée dans `shop_editions_announced`. Pour rejouer l'étape 1 :
`DELETE FROM shop_editions_announced;` dans le psql du conteneur de test.

## 4 septies. Scénario — lot 3b (demandes validées par un modo)

Il faut : une saison ouverte, un salon staff et un salon `#vitrine` (seul le bot y écrit), le bot avec
**Gérer les rôles**, un compte **A** avec au moins 26 000 pièces (`/currency give`) et un compte modo **M** (Gérer les rôles ou
Exclure temporairement ; un modo ne peut pas traiter sa propre demande).

| # | Action | Attendu |
|---|---|---|
| 1 | `/setup boutique staff:#staff vitrine:#vitrine` | réponse : les demandes arrivent dans `#staff`, les mises en avant dans `#vitrine` |
| 2 | A : `/boutique`, catégorie « ✍️ Sur demande » | trois demandes : titre perso 8 000, rôle perso 15 000, mise en avant 1 500, chacune avec « Demander » |
| 3 | A demande un titre « Le Roi » | 8 000 débités ; message éphémère « demande envoyée » ; carte dans `#staff` avec Accepter / Refuser |
| 4 | A redemande un titre | refusé : « déjà une demande de ce type en attente », rien de débité |
| 4 bis | A (sans droit de modo) clique Accepter sur sa carte ; puis un titre avec un emoji (« Roi 👑 ») | « Seuls les modos… » ; le titre avec emoji est refusé tout de suite, rien de débité |
| 5 | M accepte le titre | carte « ✅ Acceptée par M », sans boutons ; MP à A ; dans `/profil-modifier`, « ✍️ Le Roi » est portable ; une fois porté, il apparaît sur `/profil`, le podium et la carte de niveau |
| 6 | A demande un rôle (couleur `rouge`) | refusé tout de suite (« #RRGGBB »), rien de débité |
| 7 | A demande un rôle « Chevalier » `#ff8800` ; M refuse avec un motif | carte « ❌ Refusée par M : motif » ; MP à A avec le motif ; 15 000 rendus |
| 8 | A redemande le rôle ; M accepte | rôle « Chevalier » orange créé juste sous le rôle du bot, donné à A ; son pseudo est orange même avec une couleur achetée portée ; le rôle n'est pas mentionnable |
| 9 | A demande une mise en avant (titre `@everyone regardez`, un lien, une image) ; M accepte | carte publiée dans `#vitrine` avec un fil ; **personne n'est notifié** |
| 10 | A redemande une mise en avant | refusé : « une seule par semaine » |
| 11 | Échéance : A demande un titre ; dans le psql de test `UPDATE shop_requests SET expires_at = NOW() WHERE status = 'pending';` puis relancer le bot | au démarrage : carte « ⌛ Sans réponse sous 48 h : remboursée », MP à A, 8 000 rendus |
| 12 | `/setup boutique` (sans option) | les couleurs sont replacées **sous** le rôle « Chevalier » |
| 13 | A quitte le serveur de test (ou un admin l'expulse) | le rôle « Chevalier » est supprimé |

Base de test : `SELECT id, kind, status FROM shop_requests ORDER BY id;` pour suivre les demandes.

## 4 octies. Scénario — « images partout »

Il faut : le bot avec **Joindre des fichiers** dans les salons customs, LoLdle et anniversaires ; lol-amis
joignable ; des comptes qui portent un cadre, un titre, une couleur, et si possible une édition limitée
(`/boutique-admin` pour en donner) ; un joueur **invité** (sans Discord).

| # | Action | Attendu |
|---|---|---|
| 1 | Ouvrir une custom, la remplir à 10, « Générer les équipes » | la carte devient une image : bleu à gauche, rouge à droite, un poste par ligne ; cadre, couleur, titre et rang de chacun ; l'invité en gris ; les boutons dessous |
| 2 | Regarder la carte sur un téléphone | pseudos et rangs lisibles sans ouvrir l'image |
| 3 | « Regénérer », puis « Échanger » | l'image suit en quelques secondes, sans deuxième message |
| 4 | « Bleu gagne » | bandeau VICTOIRE côté bleu, côté rouge assombri |
| 5 | « Partie suivante », puis « Fin de soirée » | nouvelle image « PARTIE 2 » ; à la fin l'image disparaît, l'embed de clôture revient |
| 6 | Retirer **Joindre des fichiers** au bot dans le salon, puis refaire une custom | les équipes s'affichent en texte, les boutons marchent ; remettre la permission |
| 6 bis | Un joueur prend un pseudo stylisé ou en emoji (« 𝕱𝖑𝖔 », « 🦊 »), puis « Regénérer » | « Flo » ; son nom d'utilisateur Discord pour l'emoji seul |
| 7 | Jouer au LoLdle avec un compte qui porte un cadre et une couleur | sa partie montre le cadre et le pseudo coloré ; le lendemain, le récap aussi |
| 8 | Deux anniversaires du jour (`/birthday set`), puis dans le psql de test `UPDATE birthday_announcements SET last_wishes_on = CURRENT_DATE - 1;` | un seul message en français, une carte par personne (cadre, titre, âge, pièces si versées) ; seules ces deux personnes sont notifiées |
| 9 | `/birthday set` avec le 31/02 | refusé : la date n'existe pas |
| 10 | `/boutique` avec peu de pièces | sous chaque objet trop cher, « Il te manque … 🪙 » ; « Page 1/… » en bas |
| 10 bis | Ouvrir la cabine d'essayage, changer deux fois de cadre très vite | l'aperçu apparaît seul à l'ouverture, puis après le dernier choix |
| 10 ter | `/boutique` ouverte, acheter en cabine, revenir et changer de catégorie | le solde est à jour |
| 11 | Regarder la vitrine (`/setup boutique`) | le bas de l'image est lisible, rien ne se chevauche |

## 4 nonies. Customs : relais, créneaux, remplacement, formats

Il faut lol-amis joignable et 10 joueurs ; la plupart peuvent être des **invités** (« Invité »). Prévoir deux comptes
Discord : l'organisateur (A) et un inscrit (B).

| # | Action | Attendu |
|---|---|---|
| 1 | `/custom lancer creneaux:20h 21h`, A et B votent, B clique « Pas dispo » | les noms sous chaque créneau ; B passe dans « Pas dispo » et perd ses votes |
| 2 | A valide un créneau, on complète à 10 avec des invités, **B** clique « Générer » | quatre choix moins « Revanche » ; après « Équilibré », les équipes arrivent et la carte dit que B l'a fait |
| 3 | Un compte non inscrit clique « Bleu gagne » | refusé, rien ne change |
| 4 | « Remplacer » un joueur pendant la partie | le remplaçant prend le même côté et le même poste, l'équilibre change ; il est encore là à la partie suivante |
| 5 | « Bleu gagne », puis « Corriger : Rouge gagne » | le bandeau change de côté ; dans lol-amis, la partie est au nom de Rouge |
| 6 | « Partie suivante » → « Revanche » | mêmes équipes, côtés inversés, « Série 1 – 0 » du bon côté |
| 7 | « Partie suivante » → « Capitaines », A et B capitaines | chacun choisit à son tour joueur et poste ; l'autre est refusé ; à la fin l'image arrive |
| 8 | Redémarrer le bot au milieu d'un choix de capitaines | « Choisir » marche toujours, les choix faits sont là |
| 9 | « Partie suivante » → « Hasard », puis « Fin de soirée » (A) | la carte finale donne le nombre de parties et qui a le plus gagné |

### Fil privé des joueurs (31/12, branche `feat/customs-fil`)

Le bot a besoin de **Créer des fils privés** et **Envoyer des messages dans les fils** dans le salon des customs.

| # | Action | Attendu |
|---|---|---|
| 1 | A lance une custom `heure:` dans moins de 15 min, B clique « Je joue » | un fil privé « ⚔️ Custom … » s'ouvre avec A et B ; un compte non inscrit et non modo ne le voit pas |
| 2 | On attend le rappel | il arrive dans le fil, pas dans le salon |
| 3 | B clique « Me retirer » | B sort du fil |
| 4 | « Annuler » | le fil est archivé |

## 4 decies. Stats des customs (31/12)

| # | Action | Attendu |
|---|---|---|
| 1 | `/custom classement` | image des 10 premiers, ta ligne en plus si tu es plus bas ; séries, duos et records dessous |
| 2 | `/custom classement tri:KDA` | l'ordre change et la colonne KDA est en doré |
| 3 | `/custom stats` puis `/custom stats membre:@ami` | la carte du joueur, avec son cadre et son titre |
| 4 | `/custom stats` d'un membre non relié | une phrase qui renvoie vers `/custom lien` |
| 5 | Arrêter lol-amis de test, relancer `/custom classement` | « Le générateur d'équipes (lol-amis) ne répond pas » |

## 5. Bascule de la prod (après des tests concluants)

1. Merger la branche, laisser Komodo redéployer (mode texte inchangé, rien ne bouge).
2. Créer le forum `#paris` sur le vrai serveur, puis `/setup betting salon:#paris staff_channel:…`.
3. Laisser se régler les paris encore ouverts dans les anciens salons `betting*`, puis les archiver
   ou les supprimer.
4. Réorganiser les autres salons avec les `/setup` du guide (`01-salons-paris-design.md` § Guide).
