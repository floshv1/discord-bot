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

## 5. Bascule de la prod (après des tests concluants)

1. Merger la branche, laisser Komodo redéployer (mode texte inchangé, rien ne bouge).
2. Créer le forum `#paris` sur le vrai serveur, puis `/setup betting salon:#paris staff_channel:…`.
3. Laisser se régler les paris encore ouverts dans les anciens salons `betting*`, puis les archiver
   ou les supprimer.
4. Réorganiser les autres salons avec les `/setup` du guide (`01-salons-paris-design.md` § Guide).
