# Customs : stats dans Discord — design

31/12/2026. Suite de `customs-design.md`. lol-amis calcule déjà tout ; le bot ne fait que montrer.

- **`/custom classement [tri]`** (public) : image des 10 premiers, avec cadre, couleur et titre de la boutique ;
  colonnes V–D, % V, KDA, MVP, note. La ligne de celui qui demande est ajoutée s'il est plus bas. Tri par note
  (défaut, comme le site), victoires, KDA ou MVP. Sous 3 parties, un joueur passe après les autres (comme le site).
  Sous l'image : séries en cours, meilleurs duos, duos maudits, records.
- **`/custom stats [membre]`** (public) : carte d'un joueur : victoires, note, KDA, MVP, niveau et bilan par poste,
  champions, 10 dernières parties, série, meilleur coéquipier.
- La carte de fin de soirée rappelle ces deux commandes.
- **Sans import depuis le client League**, une partie n'a ni KDA ni note : les victoires viennent donc de toutes les
  parties (`/api/games`), le reste des parties importées. Si personne n'a de note, le tri passe aux victoires.
- **Écarté** : recopier les stats dans la base du bot (deux vérités), refaire les notes dans le bot, stats par saison
  (lol-amis ne connaît pas les saisons du bot ; à voir si tu les veux).
- Image impossible → texte. lol-amis injoignable → message habituel. Aucune migration, rien à changer dans lol-amis.
