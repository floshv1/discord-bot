# Sous-projet 2 — Niveaux, saisons, économie et boutique : design

Brainstorming du 03 et 04/12/2026. Maquettes et clichés :
https://claude.ai/artifact/FnRpQL7kZ876wVRm9n13Mx (rangées 2 à 5 = ce que Discord permet vraiment).
Stats de calage : `stats-economie.sql` et `README.md` § Stats réelles.

## Objectif

Donner une raison d'être actif et d'avoir des floshcoins : des **niveaux** qui récompensent
l'écrit et le vocal, des **saisons** annuelles, une **boutique** d'objets surtout visuels, et un
**profil en image** qui rend ces objets visibles par tout le serveur. Aujourd'hui l'économie dort :
le solde médian est le solde de départ (1 000) et les paris n'ont plus qu'un parieur.

## Décisions actées

- **Deux compteurs d'XP** alimentés par les mêmes actions : **saison** (remis à zéro chaque année)
  et **global** (jamais remis à zéro). Le **global donne les rôles** (Niveau 10, 20, 30…, seul le
  plus haut est gardé). La saison donne les pièces de palier, le classement de l'année et un badge
  souvenir.
- **Remise à zéro au lancement de la grande MAJ** : XP et floshcoins repartent à zéro pour tout le
  monde. La saison 1 va du lancement au Wrapped de décembre 2027 ; ensuite d'un Wrapped au suivant.
  Pas de pièces ni d'XP rétroactives.
- **Les achats sont gardés** d'une saison à l'autre ; seul le solde repart à zéro.
- **Anti-spoil du Wrapped** : rien de ce que le Wrapped révèle n'apparaît en continu (morceau
  préféré, duo vocal, profil type, heures et salon favoris, « Top X % », compteurs bruts de
  messages ou d'heures de vocal). Le profil montre progression et objectifs.
- **Images** (Pillow, comme le Wrapped) pour ce qui se montre ; **texte et composants** pour ce qui
  bouge ou porte des boutons (boutique, confirmations).
- Couleur de pseudo = **rôle Discord** ; titre, cadre, fond et badges = **sur les images du bot
  seulement** (Discord ne permet rien d'autre).

## 1. XP et niveaux

**Gains d'XP**

| Source | XP | Garde-fous |
|---|---|---|
| Message | 20 | au plus 1 fois par minute ; ignoré si moins de 5 caractères sans pièce jointe ; salons exclus configurables (bots, `#jeux`…) |
| Vocal | 1 par minute | seulement à 2 vrais membres ou plus dans le salon (bots exclus), hors AFK, sans sourdine (`self_deaf`/`deaf`) ; 1/min jusqu'à 120 min par jour, puis 1 toutes les 2 min jusqu'à 360 min, puis rien |

Jour = jour civil de Paris, comme le reste du bot.

**Courbe** : le niveau 1 coûte 200 XP, chaque niveau coûte 10 % de plus que le précédent
(`cout(n) = 200 × 1,1^(n-1)`). Calage sur les stats réelles : niveau 10 en ~3 semaines pour un
membre médian (12 jours au p75), niveau 20 en ~3 mois (6 semaines), et en un an les niveaux 34
(médiane), 41 (p75), 45 (p90). Fonctions pures `level_of(xp)` et `progress(xp)` dans `levels/rules.py`.

**Montées de niveau**
- Palier de **saison** : `niveau × 20` pièces (écriture de grand livre `level_reward:<saison>:<niveau>`,
  ce qui la rend idempotente).
- Palier de **global** multiple de 10 : rôle « Niveau N » attribué, l'ancien retiré. Rôles créés et
  rangés par `/setup niveaux` (sans permission, sous les rôles de couleur).
- Annonce dans `#jeux` : une ligne de texte pour un palier ordinaire ; une **carte image** en bandeau
  (1080×540) pour un palier de rôle. Option de config : tout en message privé.

**Mise en œuvre** : un cog `levels`. Les messages passent par son propre `on_message` (pas par celui
des logs, qui a sa propre liste de salons ignorés). Le vocal par une boucle `tasks.loop(minutes=1)`
qui parcourt les salons vocaux de la guilde ; le compteur de minutes du jour est en base pour
survivre à un redémarrage. L'XP est écrite par lots (une transaction par minute de boucle), pas
une requête par message.

## 2. Gains de pièces

| Source | Montant |
|---|---|
| `/claim` | 100 par jour (inchangé) |
| Victoire au LoLdle | 150 en 3 essais ou moins, 100 en 6 ou moins, 50 au-delà ; + 10 par jour de série en cours, plafond + 100 |
| Palier de saison | niveau × 20 |
| Succès | 300 à 2 000 selon le succès (§ 5) |
| Anniversaire | 500, le jour même |

Estimation : 2 000 à 3 000 pièces par mois pour un membre médian, 5 000 à 6 000 pour un très actif.

**Gains LoLdle** : une victoire peut venir de Discord ou de l'Activity (service à part). Les gains
sont versés par un **balayage idempotent** des `loldle_results` sans écriture `loldle_win:<jour>`
au grand livre, lancé à chaque événement `win` et à la reconnexion (`_on_connect`), comme les
annonces actuelles. La **série** est calculée sur les jours consécutifs gagnés, gels compris (§ 4).

## 3. Saisons et remise à zéro

- Table `seasons (guild_id, number, started_at, ended_at)`. Saison courante = la seule sans `ended_at`.
- **Lancement** (`/saison-admin lancer`, admin, confirmation par bouton) :
  1. refuse tant qu'il reste des marchés de paris ouverts ou verrouillés (la commande les liste ;
     l'admin les règle ou les annule avec les outils existants) ;
  2. pour chaque portefeuille, une écriture `season_reset` de `-solde` : le grand livre reste juste ;
  3. ouvre la saison 1. L'XP globale démarre à zéro elle aussi (premier lancement seulement).
- **Fin de saison** (à la sortie du Wrapped, même commande `/saison-admin terminer`) : fige le
  résultat de chacun (`season_results` : niveau, rang, XP), attribue le badge « S<année> · niv. N »,
  publie la carte souvenir, remet XP de saison et soldes à zéro, ouvre la saison suivante.
- **Nouveaux membres** : portefeuille créé à 0 (au lieu de 1 000). `STARTING_BALANCE` passe à 0 ;
  le premier `/claim` suffit pour démarrer.

## 4. Boutique

Prix calés pour qu'un objet courant coûte quelques semaines et un objet prestigieux plusieurs mois.
Le catalogue vit dans le code (`shop/catalog.py`), pas en base : un objet = clé, catégorie, prix,
type (permanent, usage unique, durée), validation requise ou non, disponibilité (dates pour les
éditions limitées).

**Apparence (permanent)**

| Objet | Prix | Notes |
|---|---|---|
| Couleur de pseudo | 2 000 | 8 couleurs ; une fois achetée, on change gratuitement entre elles |
| Couleur premium | 6 000 | teintes réservées ; donne aussi accès aux 8 de base |
| Titre (liste) | 1 000 | un titre de la liste ; chaque titre s'achète à part |
| Titre perso | 8 000 | texte libre, validé par un modo |
| Cadre de profil | 3 000 | doré, néon, givré… ; chaque cadre s'achète à part |
| Fond dégradé | 1 500 | chaque fond s'achète à part |
| Couleur d'accent | 800 | une fois ; ensuite choix libre dans une palette |
| 4e / 5e emplacement de badge | 1 500 / 3 000 | 3 emplacements de base |
| Rôle perso | 15 000 | nom et couleur, validé par un modo ; créé par le bot |

**Fonds splash** : gratuits, débloqués par la collection LoLdle (§ 6).

**Prestige** : couleur « Or du serveur », un seul porteur, **enchères mensuelles** (lot 3).

**Privilèges et jeux**

| Objet | Prix | Type |
|---|---|---|
| Morceau en tête de file | 300 | usage unique, utilisé par `/play` (option « en premier ») |
| Pari sans frais | 100 | usage unique, utilisé automatiquement par `/bet create` |
| Salon vocal perso | 1 500 | 24 h ; créé par le bot dans une catégorie dédiée, supprimé à l'échéance |
| Épingler un message | 800 | 24 h ; commande de menu contextuel sur un message à soi, désépinglé ensuite |
| Gel de série LoLdle | 800 | usage unique, consommé automatiquement un jour sans victoire ; 3 au plus en réserve |
| Indices LoLdle | 100 / 150 / 200 | remplace 25 / 50 / 100 dans `loldle/rules.HINTS` |

**Social**
- **Offrir des pièces** : `/donner` avec 5 % de taxe versés à la banque (`HOUSE_USER_ID`), minimum
  100, au plus 5 000 par jour et par donateur.
- **Offrir un objet** : acheté au prix normal, livré dans l'inventaire du destinataire.
- **Mise en avant de contenu** : 1 500, une par membre et par semaine (§ 8).

**Éditions limitées** : objets datés (ex. pack de Noël, ~3 000), visibles seulement dans leur fenêtre.

**Retirés** : statut du bot, « faire parler le bot » (abus), boost d'XP (achète du classement),
rejouer le LoLdle d'hier (réponse déjà connue).

**Interface** : `/boutique`, réponse éphémère en composants v2 (discord.py 2.7) : catégorie par menu
déroulant, 5 objets par page avec un bouton prix à droite, pages Précédent / Suivant, « Mes objets ».
Bouton grisé si pas assez de pièces ou déjà possédé. Pour un titre, un cadre, un fond ou un accent,
l'achat passe par la **cabine d'essayage** (§ 11) : le membre compose fond, cadre, titre, couleur et
accent, voit sa vraie carte de profil habillée ainsi, puis achète le tout en une fois.

**Achat** : une transaction Postgres verrouille le portefeuille, vérifie le solde, écrit
`shop:<clé>` au grand livre et ajoute l'objet à `shop_inventory`. Rien n'est débité si l'objet ne
peut pas être livré (rôle impossible à attribuer : on rembourse dans la même transaction).

**Couleurs** : rôles créés par `/setup boutique`, placés **au-dessus** des rôles de niveau (Discord
prend la couleur du rôle le plus haut) et sous le rôle du bot. Un membre n'a qu'un rôle de couleur.

## 5. Succès

Catalogue dans le code. Chaque succès : clé, nom, description, condition, pièces, caché ou non.
Table `achievements (guild_id, user_id, key, unlocked_at)`. Vérifiés à l'événement qui peut les
débloquer (message, minute de vocal, victoire LoLdle, pari réglé, custom, achat) et par un balayage
de nuit. Comme le reste, ils comptent **depuis le lancement**. Liste proposée (à valider) :

| Succès | Condition | Pièces |
|---|---|---|
| Premiers mots | 50 minutes de messages | 200 |
| Bavard | 500 minutes de messages | 500 |
| Pilier du chat | 2 000 minutes de messages | 1 000 |
| Dans le vocal | 10 h de vocal | 200 |
| Toujours là | 100 h de vocal | 500 |
| Résident | 500 h de vocal | 1 000 |
| Premier essai | LoLdle trouvé du premier coup | 400 |
| Série de 7 jours | 7 victoires LoLdle d'affilée | 300 |
| Série de 30 jours | 30 victoires d'affilée | 800 |
| Série de 100 jours | 100 victoires d'affilée | 2 000 |
| Collectionneur | 50 champions dans la collection | 600 |
| Encyclopédie | 150 champions | 2 000 |
| Joueur de customs | 10 parties de custom | 300 |
| Habitué des customs | 50 parties | 800 |
| Organisateur | lancer 5 customs | 500 |
| Oracle | gagner un pari à cote 4 ou plus | 500 |
| Parieur averti | 10 paris gagnés | 400 |
| Podium | finir une semaine dans le top 3 vocal ou XP | 400 |
| Mécène | offrir 5 000 pièces au total | 300 |
| Premier achat | acheter un objet | 100 |
| Niveau 10 / 25 / 50 | niveau global | 300 / 800 / 2 000 |
| Couche-tard (caché) | un message entre 3 h et 5 h | 300 |
| Fidèle (caché) | se connecter au vocal 30 jours différents | 500 |

Les succès cachés s'affichent « ??? » tant qu'ils ne sont pas débloqués.

## 6. Collection LoLdle

Chaque victoire au LoLdle depuis le lancement débloque le champion du jour
(`loldle_collection (guild_id, user_id, champion_id, first_day, gold)` ; `gold` = trouvé en 3 essais
ou moins). Un champion débloqué donne son **splash** comme fond de profil, gratuitement. Le bot sait
déjà télécharger les splash (indice « splash ») ; les images sont mises en cache sur disque.

## 7. Profil, images et classements

**Module de dessin commun** `bot/render/` : polices, `clean_text`, dégradés, avatar rond avec cadre,
pastilles, barres, fond splash avec fondu. Repris de `wrapped/cards.py` et `loldle/images.py`, qui
l'utilisent ensuite. Un cadre ou un titre acheté apparaît ainsi sur toutes les images.

**`/profil [membre]`** : carte 1080×1350. Avatar et cadre, pseudo dans sa couleur, titre, niveau
global (et rôle), niveau de saison et rang, barre de progression, collection, section LoL (rang
lol-amis et poste préféré, s'il est lié), badges choisis. Boutons : Saison / Global, Collection,
Succès, Mes objets (réponses éphémères). Réponse publique, image régénérée à chaque appel.

**Personnalisation** : `/profil modifier`, éphémère : menus pour le fond (dégradés possédés +
splash de la collection), le cadre, le titre, l'accent, les badges affichés (selon les emplacements).

**`#classements`** : messages du bot modifiés sur place (pas de notification) :
1. podium image **XP de saison**, top 5, toutes les heures ;
2. podium image **vocal de la semaine**, top 5 (remplace le classement vocal actuel) ;
3. texte : top global et top floshcoins (remplace le classement de pièces actuel).

Bouton « Ma position » : réponse éphémère (« Tu es 7e, 1 300 XP derrière Nez »). Salon configuré
par `/setup classements`.

## 8. Demandes validées par un modo

Titre perso, rôle perso et mise en avant de contenu suivent le même circuit :
1. formulaire (modal) depuis la boutique ;
2. le prix est **débité tout de suite** (`shop_hold:<id>`), la demande part dans `#staff` avec
   Accepter / Refuser (table `shop_requests` : type, contenu, statut, montant, échéance, message staff) ;
3. accepté : livraison (titre ajouté, rôle créé, carte publiée) ; refusé : remboursement
   (`shop_refund:<id>`) et motif en message privé ; **sans réponse sous 48 h** : remboursé.

**Mise en avant** : titre, lien, court texte, image facultative ; une par membre et par semaine ;
publiée par le bot dans **`#vitrine`** (📌 Infos, seul le bot écrit, un fil par publication) ;
**jamais de @here**.

## 9. Configuration, administration, sécurité

- `/setup niveaux` (salon d'annonce, salons exclus, création des rôles de niveau),
  `/setup boutique` (rôles de couleur, catégorie des salons perso, `#vitrine`),
  `/setup classements`.
- `/xp-admin` : voir, ajouter ou retirer de l'XP (avec motif, journalisé dans les logs).
  `/boutique-admin` : rembourser, retirer un objet, voir l'inventaire d'un membre.
- Permissions du bot : **Gérer les rôles** (rôle du bot au-dessus des couleurs), Gérer les salons
  (salons perso), Gérer les messages (épingles).
- Textes libres (titre perso, mise en avant) : toujours validés par un modo ; `clean_text` avant
  dessin ; mentions désactivées (`AllowedMentions.none()`) dans toute publication.
- Données perso : les compteurs restent en base pour les succès et le Wrapped, jamais affichés.

## 10. Découpage en lots

La grande MAJ est lancée (avec la remise à zéro) quand les lots 1 et 2 sont prêts.

| Lot | Contenu |
|---|---|
| 1. Noyau | module `bot/render/`, XP et niveaux, rôles de niveau, saisons et remise à zéro, gains (LoLdle, paliers, anniversaire), `/profil` de base, `#classements` en images |
| 2. Boutique | catalogue, `/boutique`, inventaire, couleurs, titres, cadres, fonds, accent, badges, aperçu, consommables (gel, indices ; file musique et pari sans frais en suspens, voir Points ouverts), `/donner`, collection LoLdle, succès, `/profil modifier` |
| 3. Après le lancement | demandes validées (titre perso, rôle perso, mise en avant + `#vitrine`), salon vocal perso, épingle 24 h, enchères de l'Or, éditions limitées |

Chaque lot a son plan et se teste sur le serveur de test (`test-serveur.md`).

## Hors de ce sous-projet

« Images partout » (équipes des customs, anniversaires, séries LoLdle, gros gains), nouveaux
mini-jeux (sous-projet 3), suggestions (sous-projet 4).

## 11. Listes du lot 2 et cabine d'essayage (validées le 04/12)

**Couleurs de pseudo** (rôles Discord, contraste ≥ 3:1 sur le thème sombre ; le thème clair n'est
pas garanti pour les teintes pastel). Pas de jaune doré : réservé à l'« Or du serveur » (lot 3).

| Base (2 000, les 8 ensemble) | | Premium (6 000 chacune) | |
|---|---|---|---|
| Corail | `#E8575A` | Lavande glacée | `#C7B8FF` |
| Orange | `#F0913A` | Pêche | `#FFB38A` |
| Menthe | `#3ECF8E` | Émeraude | `#19A974` |
| Turquoise | `#2BC0C9` | Glacier | `#8FE3FF` |
| Bleu ciel | `#4A9DF0` | | |
| Violet | `#9B6CF0` | | |
| Rose | `#EC6FB5` | | |
| Sable | `#D9B98A` | | |

**Titres** (1 000 chacun) : Légende locale, Ambianceur, Couche-tard, Tryhard, Support dévoué,
Jungler fantôme, Toujours en retard, Stratège, Philosophe, Mascotte, Chef d'orchestre, Main Yasuo.

**Cadres** (3 000 chacun) : Doré, Néon (halo), Givré, Braise (halo), Hextech, Ombre.

**Fonds dégradés** (1 500 chacun) : Aube, Océan, Forêt, Crépuscule, Aurore boréale, Lave, Minuit, Bonbon.

**Accents** (800 une fois, puis libre) : 8 couleurs, les mêmes teintes que les couleurs de base.

**Succès** : la liste du § 5, telle quelle.

**Cabine d'essayage** (décidée le 04/12) : remplace l'aperçu objet par objet. Depuis `/boutique`,
cinq menus (fond, cadre, titre, couleur, accent) listent tout le catalogue avec « possédé » ou le
prix ; choisir ne débite rien. « Voir le résultat » rend la vraie carte `/profil` du membre habillée
du choix, avec le récapitulatif (à acheter, déjà possédé, total, solde). Puis « Acheter le tout et
appliquer » (une seule transaction, rien débité si un objet ne peut pas être livré), « Appliquer »
(si tout est possédé) ou « Offrir… » (objets livrés chez un autre membre). La couleur de pseudo est
visible sur la carte avant l'achat, sur Discord seulement après. `/profil modifier` est la même
vue réduite aux objets possédés. Un rendu toutes les 3 s au plus par membre.

## Points ouverts

**Tranché le 06/12 : les deux objets ci-dessous sont abandonnés** (ni objet, ni `/playnext` payant).

- **Morceau en tête de file (300)** : `/playnext` existe déjà et est gratuit, l'objet n'a donc pas
  d'intérêt tel quel. Retiré du lot 2 sauf décision contraire (rendre `/playnext` payant, ou le
  réserver à un rôle).
- **Pari sans frais (100)** : coûte exactement les frais d'ouverture (`CREATE_FEE = 100`), donc
  n'apporte rien. Retiré du lot 2 sauf décision contraire (baisser son prix, ou en faire une
  récompense de succès).
