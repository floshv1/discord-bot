# Lot 3a — Or du serveur et éditions limitées : design

> **06/12/2026 : l'Or du serveur est abandonné** (peu de joueurs s'y intéresseraient). Le lot 3a
> ne livre que les **éditions limitées** ; la partie « L'Or du serveur » ci-dessous est gardée pour
> mémoire. Le code de l'Or a été écrit puis retiré : il est sauvegardé dans `.git/lot3a-avec-or.diff`.

Brainstorming du 06/12/2026. Suite du design `02-economie-niveaux-design.md` (§ 4 et § 10), dont ce
document précise deux objets du lot 3. Le reste du lot 3 (demandes validées, salon vocal perso)
forme le **lot 3b**, livré plus tard.

## Intention

Après le lancement (01/01/2027), donner aux pièces des usages **rares et visibles** au-delà des
cosmétiques permanents du lot 2 :
- l'**Or du serveur** : une couleur unique qui **tourne** et qu'on peut **prendre à quelqu'un à
  tout moment**, pour créer de la tension et des annonces ;
- les **éditions limitées** : des cosmétiques **saisonniers**, en vente quelques jours, qui ne
  reviennent jamais (preuve qu'on était là).

## Objectifs, non-objectifs, anti-objectifs

- Objectifs : prendre l'Or se comprend en une phrase (« prends-le, le prix monte ») ; une édition
  limitée ouvre le **15/01/2027** (début de la saison LoL), donc le lot 3a est déployé et testé avant.
- Non-objectifs : demandes validées, salon vocal perso (lot 3b) ; **épingle 24 h retirée**
  (décidé le 06/12 : les épingles Discord ne se voient pas) ; morceau en tête de file et pari sans
  frais abandonnés.
- Anti-objectifs : un membre riche qui garde l'Or toute l'année ; un ping-pong de prises en quelques
  minutes ; des mentions ou du spam dans les annonces ; une édition qui « revient » et dévalue celles
  qui l'ont eue ; quoi que ce soit de visible avant le lancement de la saison.

## Approches

**Livraison** (choisie : A)
- A. **Deux livraisons** : 3a (Or + éditions) début janvier, 3b ensuite. Tient la date du 15/01 sans
  toucher à la branche du lancement, chaque lot reste petit à tester.
- B. Tout le lot 3 d'un bloc avant le 15/01 : un souci sur les demandes retarderait l'édition.
- C. Éditions glissées dans la branche du lancement : retouche une branche déjà testée.

**Mécanique de l'Or** (choisie : A)
- A. **Trône à prix montant** : on paie le prix affiché, le suivant monte, l'ancien porteur est
  remboursé en partie, le prix baisse avec le temps, courte protection après une prise.
- B. Taxe d'Harberger (le porteur fixe son prix et paie une taxe quotidienne) : équilibré mais dur
  à expliquer et à suivre.
- C. Prix fixe + recharge hebdomadaire : simple, sans tension.

## L'Or du serveur

**Rôle** « 👑 Or du serveur », couleur `#E8B931` (le doré réservé depuis le lot 2), créé par
`/setup boutique` **au-dessus** des rôles de couleur. Un seul porteur à la fois.

**Prix** (valeurs de départ, à recaler sur les gains réels avant la livraison) :
- prix de départ **2 000** (aucun porteur, ou début de saison) ;
- après une prise payée `P`, le prix demandé est `P × 1,20`, puis **−5 % par jour entier** écoulé
  depuis la prise, **jamais sous 2 000** ; arrondi à la dizaine. Calculé à la lecture : pas de tâche
  planifiée pour faire baisser le prix ;
- **protection 24 h** après une prise : personne ne peut la reprendre (bouton grisé « Protégé
  jusqu'à 21:30 »).

**Prendre l'Or** (une transaction, comme un achat de la boutique) :
1. verrouiller l'état de l'Or (`FOR UPDATE`) et le portefeuille du preneur ;
2. refuser si : pas de saison ouverte, preneur = porteur, protection en cours, **prix différent de
   celui affiché** au membre (« le prix a changé : X »), solde insuffisant ;
3. débiter le preneur du prix vers la banque (`crown_take:<n>`) ; rembourser l'ancien porteur de
   **50 % de ce qu'il avait payé**, depuis la banque (`crown_refund:<n>`) ;
4. enregistrer le nouveau porteur, le prix payé, l'heure ; fermer la ligne d'historique précédente ;
5. donner le rôle au preneur **dans la transaction** (rôle refusé par Discord = tout annulé, rien
   débité) ; retirer le rôle à l'ancien porteur après coup (un échec est rattrapé par la
   resynchronisation horaire, qui garantit que seul le porteur a le rôle).

**Où** : un bouton « 👑 Prendre l'Or » dans `/boutique` (section en tête : porteur, prix, protection)
et sur la **vitrine** (la ligne d'état de l'Or vit dans le texte du message, mise à jour à chaque
prise ; l'image du catalogue ne bouge pas). Une confirmation éphémère montre le prix avant de payer.

**Annonces** : dans le salon d'annonce des niveaux, « 👑 **Flo** a pris l'Or à **Bob** pour 2 880 »
(pas de mention) ; message privé à l'ancien porteur avec ce qu'il récupère.

**Fin de saison** [proposé, sans objection] : `terminer` remet l'Or à personne et le prix à 2 000,
dans la même transaction que la remise à zéro ; le rôle est retiré ensuite. Le **dernier porteur**
reçoit un badge souvenir « Or · saison N » (à côté des badges « Saison N » existants).

**Succès** « Couronné » : prendre l'Or une première fois (+100, comme les autres succès).

**Données** : l'état courant (porteur, prix payé, heure de prise) et un historique des règnes
(membre, saison, prise, perte, prix payé). Le **temps de règne** est stocké mais jamais affiché en
continu (anti-spoil) : réservé au Wrapped.

## Éditions limitées

**Principe** : une édition = **un cadre, un fond et un titre** assortis, millésimés
(« Cadre Saison LoL 2027 »), en vente dans une **fenêtre de dates** (heure de Paris, bornes
incluses). Achetés, ils restent pour toujours et se portent toujours ; hors fenêtre, ils ne
s'achètent plus et ne s'offrent plus (un cadeau est un achat).

**Prix** : cadre 3 500, fond 2 000, titre 1 500 ; **pack des trois 6 000** (achetable seulement si
on ne possède aucune des trois pièces, sinon à l'unité).

**Calendrier 2027 (saison 1)** :

| Édition | Fenêtre |
|---|---|
| Nouvelle saison LoL | 15 → 29 janvier |
| Saint-Valentin | 7 → 21 février |
| Été | 1er → 15 juillet |
| Halloween | 20 octobre → 3 novembre |
| Worlds | semaine de la finale (date fixée chaque année dans le code) |
| Noël | 10 → 26 décembre |

Seule l'édition **Nouvelle saison LoL 2027** est livrée avec le lot 3a ; chaque suivante est une
petite mise à jour du catalogue avant sa fenêtre (objets, couleurs, dates).

**Contenu de l'édition Nouvelle saison LoL 2027** [proposé] : cadre « Saison 2027 » (or et bleu
hextech, avec halo), fond « Faille de l'invocateur » (vert forêt vers bleu nuit), titre
« Saison 2027 ».

**Où** :
- `/boutique` : catégorie « ⏳ Édition limitée » en tête du menu pendant la fenêtre, avec la date
  de fin ; les objets apparaissent aussi dans la cabine d'essayage pendant la fenêtre ;
- vitrine : un bandeau « ⏳ Édition … jusqu'au 29/01 » en haut de l'image, redessinée à
  l'ouverture et à la fermeture ;
- annonce à l'ouverture dans le salon des niveaux, **une seule fois** par édition (mémorisé en base).

**Catalogue** : un objet porte, en plus, une édition facultative (nom, dates). Le reste du code
(inventaire, style porté, cadeaux) ne change pas : les clés suivent le schéma existant
(`frame:lol2027`, `bg:lol2027`, `title:lol2027`, `pack:lol2027` qui donne les trois).

## Contraintes

- Rien de visible avant l'ouverture d'une saison (règle du 05/12) : Or et éditions fermés.
- Une clé d'objet ne change jamais une fois vendue ; un objet d'édition n'est jamais remis en vente.
- Annonces : `AllowedMentions.none()`, `clean_text` avant tout dessin.
- Permissions : Gérer les rôles (rôle du bot au-dessus de l'Or).
- Migrations à partir de `042`. Tests d'abord (TDD), suite verte, ruff.
- Branche `feat/lot3a` partie de `feat/niveaux-lot1` ; scénario de test dans `test-serveur.md`.

## Laissé au constructeur

Noms des tables et des colonnes ; rafraîchissement de la vitrine (tâche horaire de la boutique qui
gère aussi l'ouverture des éditions et la resynchronisation du rôle de l'Or) ; mise en page exacte
de la section Or et du bandeau d'édition ; arrondis ; textes des messages.
