# Sous-projet « images partout » — design

Rédigé le 07/12/2026, validé et codé le 31/12/2026. Sous-projet de la grande MAJ, après les lots 3a et 3b.

## Intention

Deux raisons, choisies par le propriétaire le 06/12 :

1. **Montrer les achats de la boutique** : partout où un membre apparaît dans une image du bot, on voit
   sa couleur de pseudo, son cadre (y compris les éditions limitées à effet) et son titre. Des images
   **sobres et nombreuses**, pas des affiches à paillettes.
2. **Rendre l'info plus lisible**, en commençant par les équipes des customs (aujourd'hui un embed à deux
   colonnes de mentions, peu lisible sur mobile).

## Périmètre

| Moment | Aujourd'hui | Après |
|---|---|---|
| Équipes des customs | embed texte | image paysage avec les boutons dessous |
| Récap LoLdle du matin | image avec titre, sans cadre ni couleur | même image, avec cadre et couleur |
| Vœux d'anniversaire | une ligne de texte en anglais | une carte par membre fêté, en français |

**Non-objectifs** (écartés le 06/12) : gros gains aux paris, paliers de série LoLdle, liste des
anniversaires du mois (reste un embed), inscriptions et vote des customs (restent en texte : contenu
qui bouge, beaucoup de boutons), carte de fin de soirée des customs (reste un embed).

**Anti-objectifs** : une image qui empêche un message de partir (l'image tombe en panne → le texte
d'aujourd'hui part à la place) ; une image illisible sur téléphone ; un achat visible sur une image et
pas sur les autres.

## Approches

- **A. Un « membre » dessiné à un seul endroit, réutilisé partout — choisie le 07/12.** Un module commun
  dessine l'avatar encadré, le pseudo coloré et le titre ; chaque image ne fait que placer des membres.
  Un futur cadre ou une future édition apparaît partout sans toucher aux trois images. Coût : brancher
  le récap LoLdle, qui a son propre petit moteur, sur ce module.
- B. Chaque image dessine le style à sa façon : plus vite pour les customs seules, mais trois copies de
  la logique cadre/couleur/titre qui divergeront.

## Ce qui est décidé

### Le membre commun

- **Données** : un « look » par membre = nom affiché, avatar (octets ou rien), cadre (couleurs, halo,
  effet d'édition ou rien), titre (ou rien), couleur de pseudo (ou rien). Récupéré en un appel pour
  plusieurs membres, à partir de `shop.service.looks` (existe déjà) et des avatars Discord.
- **Avatar encadré à taille fixe** : on demande « tient dans un carré de N px » et on l'obtient, quel que
  soit le cadre. Aujourd'hui un cadre à effet (flammes…) fait une image plus grande qu'un cadre simple,
  et le podium compense à la main (`EFFECT_SCALE`, laissé tel quel) : le module commun s'en charge, les lignes
  ne sautent plus d'un joueur à l'autre.
- Sans achat : avatar sans cadre, pseudo blanc. Sans avatar : disque à l'initiale (`avatar_disc`).
- Texte nettoyé par `clean_text` (pas d'emoji : la police les dessine en carré). Un pseudo stylisé est ramené
  à des lettres simples ; s'il n'en reste rien, on écrit le nom d'utilisateur Discord.
- **Jamais bloquant** : si les looks ou un avatar ne se chargent pas, on dessine le membre sans style.
  Si l'image entière échoue, le message part comme aujourd'hui (même règle que le récap LoLdle).

### Équipes des customs

- Image **paysage 1600 × 900**, aperçu validé le 06/12 (`scratchpad`, rendu avec `bot.render.core`) :
  - en-tête : « CUSTOM · PARTIE n », score de la soirée, « BLEU 52 % » à gauche, « 48 % ROUGE » à droite ;
  - cinq lignes TOP / JGL / MID / ADC / SUP, poste au centre dans une pastille ;
  - par joueur : avatar encadré, pseudo coloré, titre en pastille **et rang lol-amis** (gardé le 06/12) ;
  - bleu sur fond bleuté à gauche, rouge sur fond rougeâtre à droite, en miroir.
- **Corrections demandées après l'aperçu** :
  - après le résultat, le camp perdant est **nettement voilé** (l'aperçu était trop subtil) ;
  - la victoire s'affiche en **bandeau** sous l'en-tête du camp gagnant, pas collée au pourcentage ;
  - une ligne sans titre ni rang (invité) a son nom **centré verticalement**.
- **Invités** (sans Discord) : initiale, nom grisé, pas de cadre ni de titre.
- Joueur lié à Discord mais parti du serveur : nom lol-amis, sans avatar ni style.
- Le message garde ses boutons (Regénérer, Échanger, Bleu/Rouge gagne, Fin ; puis Partie suivante…).
  L'image est jointe au message et **remplace l'embed** pendant la phase « équipes » ; la ligne
  « Résultat non enregistré dans lol-amis » reste visible (texte du message ou petit embed).
- **Redessin** : la carte est redessinée par un ticker de 3 s ; on ne renvoie l'image que si ce qu'elle
  montre a changé (`edit_if_changed` compare l'empreinte de l'image, dessinée seulement après un clic).
- Si Discord refuse l'image, la carte passe en texte tout de suite ; en cas de limite de débit ou de panne,
  elle est retentée une minute plus tard.
- Passage en fin de soirée ou annulation : l'image est retirée, l'embed de clôture d'aujourd'hui revient.

### Récap LoLdle

- Même image qu'aujourd'hui ; chaque joueur gagne son **cadre** (via l'avatar encadré à taille fixe) et
  sa **couleur de pseudo**. Le titre y est déjà.
- À la taille du récap (avatar de 28 px), un cadre à effet doit rester reconnaissable : le module commun
  choisit l'épaisseur du cadre selon la taille demandée.

### Vœux d'anniversaire

- **Une carte par membre fêté** (décision prise par moi, le propriétaire n'a pas tranché) : plusieurs
  anniversaires le même jour → plusieurs cartes **dans un seul message** (jusqu'à 10 fichiers).
- Contenu : « JOYEUX ANNIVERSAIRE », avatar encadré en grand, pseudo coloré, titre, âge, « +500 pièces »
  si le cadeau a été versé. Base visuelle : le cliché `7-anniversaire.png` (prototype supprimé depuis), en
  plus sobre. Format portrait ou carré : au choix du constructeur, lisible sur mobile.
- **En français** (décision prise par moi) : le texte du message aussi (« 🎂 Joyeux anniversaire à … »),
  avec les mentions pour que les membres fêtés soient notifiés.
- Le reste du cog anniversaire (commandes, liste du mois) ne change pas.

## Contraintes

- Pillow, dans le prolongement de `bot/render/core.py` ; pas de nouvelle dépendance.
- Le dessin se fait hors de la boucle (`asyncio.to_thread`), comme le Wrapped et le récap.
- Pas de nouvelle table, pas de migration.
- Tests : pytest avec les faux SQL habituels ; les images sont testées sur leurs tailles et sur
  l'absence d'erreur avec looks vides, avatars cassés, noms longs, titres longs, cadres à effet.
- Mentions : seules les personnes fêtées sont notifiées ; la carte des customs ne notifie personne.

## Laissé au constructeur

- Nom et emplacement exacts du module commun (dans `bot/render/` pour le dessin pur, la récupération
  des looks et avatars côté cogs).
- Cache des avatars (le LoLdle en garde déjà un par jour ; la carte des customs en a besoin pour ne pas
  retélécharger 10 avatars à chaque clic).
- Couleurs exactes, polices, marges, troncature des noms et titres trop longs.
- Format de la carte d'anniversaire.

## Test sur le serveur

Nouvelle section de `test-serveur.md` : une soirée custom avec des membres qui portent cadre, titre,
couleur et une édition limitée, plus un invité ; un récap LoLdle ; un anniversaire du jour (deux, pour
le message à plusieurs cartes).
