# Lot 3b — demandes validées par un modo : design

Brainstorming du 06/12/2026. Précise `02-economie-niveaux-design.md` § 8 (et ses prix). Le **salon vocal
perso est abandonné** (06/12 : « pas fou »), comme avant lui l'épingle 24 h, l'Or du serveur, le morceau
en tête de file et le pari sans frais. Le lot 3b ne contient donc que les demandes validées.

## Intention

Des objets **chers et personnels** que la boutique ne peut pas proposer tout faits, parce qu'ils
contiennent du texte ou une couleur choisis par le membre : un modo valide avant que quoi que ce soit
de public n'apparaisse.

## Objectifs, non-objectifs, anti-objectifs

- Objectifs : un circuit unique (formulaire → débit → `#staff` → accepté / refusé / 48 h) pour les trois
  demandes ; aucun texte libre publié sans validation ; jamais de pièces perdues (refus et silence
  remboursent).
- Non-objectifs : salon vocal perso, épingle, Or du serveur ; modification d'une demande en cours ;
  plusieurs titres perso par membre.
- Anti-objectifs : une mention (@everyone, @here, rôle, membre) qui part d'une demande ; un rôle perso
  qui donne une permission ; un membre débité sans recevoir ni être remboursé ; quoi que ce soit avant
  le lancement de la saison.

## Approches

Une seule voie sensée : réutiliser le circuit déjà décrit au § 8 et la mécanique d'achat de la boutique
(`service.checkout`, grand livre, banque). Écartés : validation automatique (filtre de mots, aucune
garantie sur un nom de rôle ou une image) et paiement à l'acceptation (le membre pourrait dépenser ses
pièces entre-temps et la demande acceptée ne serait plus payable).

## Les trois demandes

| Demande | Prix | Formulaire | Livraison à l'acceptation |
|---|---|---|---|
| Titre perso | 8 000 | texte, 20 caractères au plus | le titre devient un titre possédé (`title:perso`), portable partout comme les autres ; une nouvelle demande acceptée le remplace |
| Rôle perso | 15 000 | nom (32 caractères), couleur `#RRGGBB` | rôle créé par le bot, **au-dessus des rôles de couleur** (décidé : sa couleur l'emporte), sans permission, non affiché à part, non mentionnable ; un seul par membre : une nouvelle demande acceptée renomme / recolore le même rôle |
| Mise en avant | 1 500 | titre (80), lien (facultatif, http/https), texte (300), image (URL facultative) | carte publiée par le bot dans `#vitrine` + un fil pour les réactions ; **une par semaine** (lundi → dimanche, heure de Paris), comptée à la demande |

## Circuit (commun)

1. Depuis `/boutique` : une catégorie « ✍️ Sur demande » liste les trois ; le bouton ouvre le formulaire
   (modal). Refusé d'emblée : saison fermée, solde insuffisant, une demande du même type déjà en attente,
   mise en avant déjà faite cette semaine, couleur ou lien invalides.
2. Le prix est **débité tout de suite** vers la banque (`shop_hold:<id>`) ; la demande est enregistrée
   (type, contenu, montant, statut `pending`, échéance = +48 h, id du message staff).
3. Un message dans le **salon staff de la boutique** montre la demande (texte affiché tel quel, sans
   mention possible) avec **Accepter** / **Refuser** (boutons persistants).
4. **Accepter** : livraison, statut `accepted`, message staff mis à jour (« ✅ par @modo »), MP au membre.
   Si la livraison échoue (rôle refusé par Discord, `#vitrine` introuvable) : rien n'est livré, la
   demande reste en attente et le modo voit l'erreur.
5. **Refuser** : un modal demande le motif ; remboursement depuis la banque (`shop_refund:<id>`), statut
   `refused`, MP au membre avec le motif.
6. **48 h sans réponse** : une tâche (horaire) rembourse, statut `expired`, MP au membre, message staff
   mis à jour.
7. Un seul modo peut trancher : la décision est prise dans une transaction qui verrouille la demande
   (deux clics simultanés → un seul effet).

## Autour

- `/setup boutique` gagne `staff:` (salon des demandes) et `vitrine:` (salon de publication). Sans salon
  staff configuré, la catégorie « Sur demande » n'apparaît pas.
- Le membre qui quitte le serveur : son rôle perso est supprimé ; ses demandes en attente sont
  remboursées à l'échéance comme les autres.
- `/boutique-admin` : rien de nouveau (rembourser et retirer `title:perso` fonctionnent déjà).
- Le titre perso passe par `clean_text` avant tout dessin ; toutes les publications en
  `AllowedMentions.none()`.

## Contraintes

- Rien avant le lancement (`active_season` None) : catégorie absente, boutons staff inactifs.
- Migrations à partir de `043`. Tests d'abord (TDD), suite verte, ruff. Permissions : Gérer les rôles.
- Branche partie de `feat/lot3a` ; scénario dans `test-serveur.md`.

## Laissé au constructeur

Noms des tables, colonnes et custom_id ; stockage du texte du titre perso (une ligne par membre suffit) ;
mise en page de la carte staff et de la carte `#vitrine` (embed suffit) ; textes des messages.
