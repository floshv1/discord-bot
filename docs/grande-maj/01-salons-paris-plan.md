# Sous-projet 1 — plan d'implémentation

> Exécution : en natif (Claude), worktree `discord-bot-forum`, branche `feat/salons-paris-forum`
> (basée sur `origin/main`). Spec : `01-salons-paris-design.md`.

**But** : paris en salon forum (un post par marché, tags), Ligue des Champions retirée.

**Architecture** : un module `bot/cogs/betting/placement.py` isole « où et comment poser une carte »
(texte ou forum). Le cog, les vues et `/setup` passent par lui ; le reste du betting ne change pas.

## Contraintes globales

- Tags (noms exacts) : `foot` → `Foot`, `lec` → `LoL EU`, `inter` → `LoL Inter`, `custom` → `Perso` ;
  emoji `⚽`, `🎮`, `🌍`, `🎲`. Reconnaissance par nom, insensible à la casse.
- Titre : `{home} vs {away} · {jj/mm HH:MM}` (heure de Paris) ; perso : `{home}` (la question) ;
  tronqué à 100 caractères.
- Statuts finaux : `resolved`, `void` → post archivé (`archived=True`, `locked=False`).
- Migration `036_betting_forum.sql` (035 est pris par le Wrapped sur une autre branche) :
  `betting_config.board_message_id BIGINT` (post « Programme » du forum).
- Mode texte inchangé : tous les tests existants restent verts sans modification, sauf ceux qui
  listent les compétitions foot.

## Points d'attention

1. Fil archivé hors cache → `fetch_channel` (T1).
2. Édition de la carte d'un post archivé → désarchiver d'abord (T1).
3. Forum sans un tag (supprimé à la main, ou limite de 20) → post publié sans tag, pas d'erreur (T1).
4. Marché ouvert d'un ancien salon texte : reste routé par son `channel_id` (T2).
5. `/setup betting` en forum avec des salons par catégorie passés en plus → ignorés, signalé (T3).

---

### T1 — `placement.py` (pur Discord, testé avec des faux)
- `TAGS: dict[str, tuple[str, str]]` (catégorie → (nom, emoji)) ; `post_title(market) -> str`
- `is_forum(channel) -> bool` ; `async resolve(client, channel_id) -> channel | None` (cache puis `fetch_channel`, `None` si 404/403)
- `async ensure_tags(forum) -> list[str]` (crée les manquants, renvoie les noms créés)
- `tag_for(forum, category) -> ForumTag | None`
- `async post_card(channel, market, *, embed, view) -> tuple[int, int]` (forum : `create_thread` → `(thread.id, message.id)` ; texte : `send` → `(channel.id, message.id)`)
- `async open_for_edit(channel)` (fil archivé non verrouillé → `edit(archived=False)`)
- `async archive(channel)` (fil d'un forum seulement) ; `async delete_card(client, market)` (forum : supprime le fil ; texte : le message)
Tests `tests/test_betting_placement.py` : titre (match, perso, troncature) ; `post_card` forum/texte ; tag manquant → `applied_tags=[]` ;
`ensure_tags` ne recrée pas un tag présent (casse différente) ; `resolve` repli `fetch_channel` ; `archive` ignore un salon texte ; `delete_card` forum supprime le fil.

### T2 — Cog et vues
- `channel_for` : si le salon par défaut est un forum → le forum pour toute catégorie.
- `_post_fixture`, `_ensure_card`, `bet_create` → `placement.post_card` ; `_ensure_card` et `_delete_card` → `placement.resolve` / `placement.delete_card`.
- `refresh_market_message` : `resolve` + `open_for_edit`, puis `archive` si statut final.
- `_refresh_boards` : en mode forum, un post épinglé « 📅 Programme des paris » (un embed par catégorie via `build_board_embed`), id dans `betting_config.board_message_id` ; mode texte inchangé.
Tests `tests/test_betting_forum.py` : `channel_for` forum ignore les routes ; refresh d'un marché `resolved` dans un fil → édité puis archivé ; marché d'un ancien salon texte → édité là, pas archivé ;
tableau forum créé puis réédité (pas de doublon).

### T3 — `/setup betting` + Ligue des Champions + migration
- `channel: discord.TextChannel | discord.ForumChannel` ; si forum : `ensure_tags`, routes vidées (anciens tableaux supprimés), catégories passées ignorées et signalées, permissions manquantes listées.
- `COMPETITIONS = ["WC", "EC"]`, entrée `"CL"` retirée des libellés ; descriptions mises à jour.
Tests : `/setup betting` forum → `ensure_tags` appelé, `set_category_channels(guild, {})` ; liste des compétitions sans `CL`.

### T4 — Vérification + guide de test
`uv run pytest -q`, ruff ; `docs/grande-maj/test-serveur.md` (instance de test, `/setup`, scénario de test).
