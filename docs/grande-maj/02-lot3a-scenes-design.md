# Lot 3a bis — éditions limitées dessinées (contours à effet, fonds en scène) : design

Brainstorming du 06/12/2026, suite de `02-lot3a-or-editions-design.md` (éditions limitées ; l'Or du
serveur abandonné le même jour). Essai jetable validé (« ils sont tous pas mal ») : six scènes et six
contours dessinés par le bot.

## Intention

Une édition limitée doit **se voir au premier coup d'œil** et ne ressembler à aucun objet permanent :
- un **contour à effet** (flammes, givre, cœurs…), fixe, pas animé ;
- un **fond en scène** (une image, pas un dégradé) ;
- un **titre** en rapport avec l'événement.

Le tout **dessiné par le bot** : pas d'image à fournir, et **pas tout centré sur LoL** (décidé le 06/12).

## Objectifs, non-objectifs, anti-objectifs

- Objectifs : les six événements de l'année prêts d'un coup ; l'édition du 15/01 livrée avec ;
  les contours nets à toutes les tailles (podium, carte de niveau, LoLdle, profil, vitrine).
- Non-objectifs : animation (GIF) ; images fournies à la main ; splash de skins LoL ; effets
  réglables par paramètres.
- Anti-objectifs : un rendu flou ou pixellisé sur le podium ; un profil qui met plusieurs secondes à
  s'afficher ; un texte illisible sur un fond chargé ; un objet d'édition qui casse un profil une
  fois l'édition finie (il se porte pour toujours).

## Approches (choisie : A)

- **A. Un dessin par édition dans le code** : chaque édition nomme un effet de contour et une scène
  de fond, deux fonctions de dessin d'un module dédié. Netteté à toute taille, scènes libres (sapins,
  palmier, ville). Chaque nouvelle édition = une fonction écrite par Claude.
- B. Effets réglables par paramètres : édition sans code, mais les scènes de l'essai ne rentrent pas
  dans des cases génériques.
- C. Images générées une fois et enregistrées : simple, mais un contour en image se dégrade quand on
  le réduit ou l'agrandit.

## Contenu

| Clé de scène / effet | Fond | Contour | Titre proposé |
|---|---|---|---|
| `nouvel_an` / `flammes` | feux d'artifice sur une ville la nuit | flammes | (lol2027 : « Saison 2027 ») |
| `valentin` / `coeurs` | cœurs en profondeur, rose → prune (moins chargé que l'essai) | anneau rose et cœurs | « Cœur fondant » |
| `ete` / `soleil` | coucher de soleil sur la mer, palmier | rayons de soleil | « Coup de soleil » |
| `halloween` / `toiles` | lune, chauves-souris, arbre mort, citrouilles | toile d'araignée et chauves-souris (plus visibles que l'essai) | « Âme perdue » |
| `worlds` / `etoiles` | faisceaux de projecteurs, poussière dorée | étoiles dorées | « Sous les projecteurs » |
| `noel` / `givre` | nuit, flocons, sapins, collines enneigées | givre et flocons | « Esprit de Noël » |

- **Édition du 15/01** (« Nouvelle saison LoL 2027 », déjà dans le catalogue) : scène `nouvel_an`,
  contour `flammes`, titre « Saison 2027 » ; noms : cadre « Flammes de la saison », fond « Feu
  d'artifice » [proposé]. Les clés `frame:lol2027`, `bg:lol2027`, `title:lol2027` ne changent pas.
- Les **cinq autres** scènes et effets sont écrits maintenant ; chaque édition 2027 (dates du
  calendrier de `02-lot3a-or-editions-design.md`) est ensuite déclarée dans le catalogue avant sa
  fenêtre, avec de nouvelles clés (`frame:noel2027`…), une ligne par pièce.

## Comment (décidé)

- Un contour du catalogue porte en plus un **effet** facultatif ; un fond, une **scène** facultative.
  Sans effet / scène, rien ne change pour les objets permanents.
- Le dessin des cadres passe déjà partout par `render.styled_frame` : il reçoit l'effet et le dessine
  autour du disque, à la taille demandée (dessiné en plus grand puis réduit, comme dans l'essai).
  L'image grandit de la place de l'effet ; les appelants la centrent déjà sur sa largeur — à vérifier
  sur le podium et la carte de niveau.
- La carte de profil (et donc la cabine d'essayage) dessine la scène au lieu du dégradé, assombrie
  pour que le texte reste lisible.
- Vitrine : le bandeau d'édition montre la vraie scène et le vrai contour (au lieu d'un dégradé et
  d'un anneau).
- Le dessin est **déterministe** (graine fixe par scène) et **gardé en mémoire** par taille : une
  scène n'est calculée qu'une fois par démarrage.

## Contraintes

- Tests d'abord (TDD) ; suite verte ; ruff. Pillow seulement, aucune dépendance nouvelle.
- Un profil s'affiche en moins d'une seconde de plus qu'aujourd'hui, même au premier dessin.
- Un effet ou une scène inconnus (édition retirée du code) retombent sur l'anneau / le dégradé.
- Même branche que le lot 3a (pas encore commité) ; scénario de test mis à jour dans
  `test-serveur.md` § 4 sexies.

## Laissé au constructeur

Noms du module et des fonctions ; détail graphique de chaque scène (en partant de l'essai, en allégeant
Saint-Valentin et en grossissant les chauves-souris d'Halloween) ; taille exacte des effets par rapport
au disque ; niveau d'assombrissement ; mise en cache.
