# Customs : soirée partagée, créneaux avec les noms, remplacements, formats — design

31/12/2026. Demandé par Flosh. État : **validé et codé le 31/12**, à tester sur le serveur.

## Pourquoi

- Quand l'organisateur n'est pas là, personne ne peut faire avancer la soirée.
- Avec plusieurs horaires, on voit un nombre et pas qui vient.
- Remplacer quelqu'un une fois les équipes faites est impossible.
- Les équipes sont toujours faites de la même façon.

**Pas dans ce lot** : les stats (lot suivant), le fearless et les brackets, les parties à moins de 10,
la modification de lol-amis.
**À éviter** : une carte noyée sous les boutons, ou une soirée bloquée parce qu'une personne est partie.

## Approches étudiées

| Sujet | Retenu (validé le 31/12) | Écarté |
|---|---|---|
| Horaires | notre carte, avec les noms | sondage Discord : noms cachés derrière un clic, inscriptions à part |
| Relais | tous les inscrits ont la main | co-organisateur à nommer : bloque pareil s'il n'est pas là |
| Équipes | quatre formats choisis avant chaque partie | un format fixé pour toute la soirée |

## 1. Qui peut faire quoi

- **Inscrits (liste d'attente comprise), organisateur, modos** : générer, regénérer, échanger, remplacer,
  ajouter un invité, donner ou corriger le gagnant, partie suivante.
- **Valider un créneau avant 10 votes** : ceux qui ont voté pour ce créneau, l'organisateur, les modos.
- **Annuler et fin de soirée** : organisateur et modos, comme aujourd'hui.
- La carte affiche la dernière action en petit : « 🔁 Nez a remplacé Teo par Mara ».
- Plus de monde peut cliquer, donc plus d'erreurs : après le résultat, un bouton **↩️ Corriger** inverse le
  gagnant tant que la partie suivante n'est pas lancée. `/custom corriger` reste pour les modos.

## 2. Vote des créneaux

```
20h  ▓▓▓▓░░░░░░ 4    Nez, Teo, Kiwi, Mara
21h  ▓▓▓▓▓▓▓░░░ 7    Nez, Teo, Kiwi, Mara, Jules, Sacha, Noa
🚫 Pas dispo (1)     Ilyes
```

- Les noms sont des mentions dans l'embed : ils suivent le pseudo et ne notifient pas.
- Nouveau bouton **🚫 Pas dispo** : retire les votes de la personne. Voter ensuite l'enlève de cette ligne.
- Au-delà de 15 noms par ligne : « +3 ».
- Le premier créneau à 10 l'emporte et inscrit ses votants, comme aujourd'hui.

## 3. Remplacer

Bouton **🔁 Remplacer** pendant une partie et entre deux parties :

1. Qui sort ? (les 10 joueurs)
2. Qui entre ? (liste d'attente d'abord, puis les autres joueurs lol-amis ; sans Discord = invité)

- Le remplaçant prend le côté, le poste **et le rang d'inscription** du sortant. Sans ce rang, un 12e
  inscrit entré en jeu ressortirait à la partie suivante au profit du 11e.
- Le sortant est désinscrit ; il peut recliquer **✋ Je joue** pour passer en liste d'attente.
- L'équilibre est recalculé par lol-amis. S'il est mauvais, **Regénérer** refait les équipes.
- **✋ Je joue** reste visible pendant une partie, pour remplir la liste d'attente.
- lol-amis injoignable : rien ne change et le bot le dit.

## 4. Formats

**Générer**, **Partie suivante** et **Regénérer** ouvrent le même choix, visible du cliqueur seul :

| Format | Équipes | Postes |
|---|---|---|
| ⚖️ Équilibré | lol-amis, comme aujourd'hui | lol-amis |
| 👑 Capitaines | choix à tour de rôle, 1-2-2-2-1 | choisis avec le joueur |
| 🎲 Hasard | tirage total | tirés aussi |
| 🔄 Revanche | les mêmes, côtés inversés | les mêmes |

- **Capitaines** : le cliqueur désigne deux capitaines ou les tire au sort. La carte montre les deux équipes
  qui se remplissent et à qui c'est le tour. Le capitaine choisit un joueur et son poste, et joue lui-même le
  poste qu'il laisse libre. Un modo ou l'organisateur peut choisir à la place d'un capitaine absent. **Abandonner le
  draft** revient au choix du format. Le draft est en base : il survit à un redémarrage.
- **Revanche** : proposée seulement après une partie terminée, si les 10 joueurs sont toujours là.
- Tous les formats sont envoyés à lol-amis et comptent dans la cote.

## 5. Score

- Le score suit **les équipes**, plus la couleur : il s'affiche pendant une série de revanches (« Série 2 – 1 »)
  et repart de zéro avec de nouvelles équipes. Hors série, l'image n'affiche pas de score.
- Remplacer un joueur garde la série ; échanger deux joueurs de camps opposés en démarre une nouvelle.
- Carte de fin : nombre de parties et joueurs avec le plus de victoires, à la place du score bleu – rouge.

## Données (migration `044_customs_formats.sql`)

- `custom_games` : `format`, et `series` (numéro de la première partie de la série).
- `customs` : `draft` (JSONB, vide hors draft) et `last_action` (texte).
- `custom_unavailable` : (custom, membre).
- Les soirées passées gardent leur affichage ; leurs parties valent « équilibré », une série chacune.

## Points d'attention pour le code

- **Deux clics en même temps** (deux inscrits lancent la suite, deux choix de capitaine) : une seule écriture
  conditionnelle gagne, l'autre reçoit un message clair. Même règle que `claim_winner` et `add_game`.
- **Résultat non envoyé puis revanche** : `find_game` reconnaît une partie à ses équipes, or la partie 3
  d'une série a les mêmes que la partie 1. Les résultats en attente partent donc dans l'ordre, avant le nouveau.
- Les équipes affichées dans un sélecteur ouvert peuvent dater : le remplacement et l'échange relisent la
  partie avant d'écrire.
- Discord limite un menu à 25 choix : la liste des joueurs garde ses pages.
- Les anciens boutons des cartes déjà postées continuent de marcher.

## Livraison

Branche `feat/customs`, partie de `feat/images-partout`, en deux étapes testables :
**A.** relais, créneaux, remplacement ; **B.** formats et score. Puis un design à part pour les stats.
