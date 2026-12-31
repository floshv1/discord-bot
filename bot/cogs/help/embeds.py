from __future__ import annotations

import discord

from bot.cogs.betting.service import CREATE_FEE

# Features that only exist once an admin has run the matching /setup. Advertising a
# command whose channel doesn't exist yet just sends members into a dead end, so each
# of these is listed only when it's actually configured.
CONFIGURABLE = [
    (
        "currency",
        "🪙 FloshCoins",
        [
            "`/balance` — check your wallet (or someone else's)",
            "`/claim` — collect your daily coins (resets at midnight, Paris time)",
        ],
    ),
    (
        "betting",
        "🎲 Betting",
        [
            f"`/bet create` — open a bet on anything, with two outcomes (costs {CREATE_FEE} 🪙)",
            "`/bet mine` — see the bets you currently have riding",
            "`/bet resolve` / `/bet cancel` — settle a bet you opened",
            "Press the buttons on a match card to stake. Payouts are pooled: "
            "winners split the losers' stakes, so the odds move until it locks.",
        ],
    ),
    (
        "customs",
        "⚔️ Customs LoL 5v5",
        [
            "`/custom lancer heure:21h` — ouvre l'inscription (ou `creneaux:20h 21h 22h` pour voter l'heure)",
            "Clique **✋ Je joue** ; à 10, n'importe quel inscrit choisit comment faire les équipes : équilibrées, "
            "par des capitaines, au hasard ou en revanche.",
            "`/custom classement` — victoires, KDA, notes, duos et records ; `/custom stats` — ta carte de joueur",
            "`/custom lien` — relie (ou corrige) ton compte à ton joueur lol-amis",
        ],
    ),
    (
        "levels",
        "⭐ Niveaux",
        [
            "Tes messages et ton temps en vocal (à plusieurs) te font gagner de l'XP et des pièces à chaque niveau",
            "`/profil` — ton niveau de saison, ton niveau global et ton rang (ou ceux d'un membre), en privé",
        ],
    ),
    (
        "shop",
        "🛒 Boutique",
        [
            "`/boutique` — couleurs de pseudo, titres, cadres, fonds et consommables, payés en floshcoins",
            "🪞 La cabine d'essayage montre ton profil habillé avant d'acheter, et permet d'offrir",
            "✍️ Sur demande : titre perso, rôle perso ou mise en avant, validés par un modo",
            "`/profil-modifier` — change ce que tu portes parmi tes objets",
            "`/donner` — donne des floshcoins à un membre (100 minimum, 5 000 par jour, 5 % de taxe)",
        ],
    ),
    (
        "rankings",
        "🏆 Classements",
        [
            "Podiums des niveaux de saison et du vocal, tops du niveau global et des pièces (chaque heure)",
            "Bouton **Ma position** — ton rang et l'XP qu'il te manque pour doubler le suivant",
        ],
    ),
    (
        "loldle",
        "🎯 LoLdle",
        [
            "`/loldle champion:…` — devine le champion du jour, en privé ; un nouveau à minuit",
            "Après 3 essais, achète des indices en FloshCoins (chacun ajoute +1 au score)",
            "`/loldle` seul — revois ta partie et tes indices",
        ],
    ),
]

# Features that work whether or not an admin has run a /setup. The first item is an
# optional feature key: music commands work everywhere, but once `/setup music` has run
# all the output lands in one channel, and the member needs to be told which.
ALWAYS: list[tuple[str | None, str, list[str]]] = [
    (
        None,
        "🎂 Anniversaires",
        [
            "`/birthday set` — enregistre ta date : le serveur te la souhaite, avec une carte",
            "`/birthday list` — les prochains anniversaires",
            "`/birthday delete` — supprime la tienne",
        ],
    ),
    (
        None,
        "✨ Wrapped 2026",
        [
            "`/wrapped` — ton année sur le serveur en cartes, à partager si tu veux (du 4/12 au 31/01)",
        ],
    ),
    (
        "music",
        "🎵 Music",
        [
            "`/play` — queue a track (join a voice channel first)",
            "`/skip`, `/pause`, `/list`, `/nowplaying`, `/lyrics`",
        ],
    ),
]

MODERATION = [
    "`/setup niveaux` — salon des annonces, salons exclus de l'XP, rôles de palier",
    "`/setup classements` — podiums et tops, remplace les anciens classements",
    "`/setup boutique` — crée les 12 rôles de couleur de pseudo, sous le rôle du bot",
    "`/boutique-admin` — inventaire d'un membre, donner, retirer ou rembourser un objet",
    "`/setup status` — see which features are configured, and which need attention",
    "`/announce` — publish a formatted announcement (opens a multi-line editor)",
    "`/kick` `/ban` `/unban` `/timeout` `/warn` `/history` — moderation, all logged",
    "`/reprimand` — send someone to the goulag",
    "`/pardon` — lift a reprimand early",
    "`/clear` — bulk-delete messages",
    "`/bet resolve` / `/bet cancel` — settle *any* stuck market, not just your own",
    "`/wrapped-admin apercu` — see a member's Wrapped cards before release",
]


# Grande MAJ features: hidden until the first season opens, so merging early spoils nothing.
LAUNCH_ONLY = {"levels", "rankings", "shop"}
# Features with no channel of their own: listed as soon as the season is open.
NO_CHANNEL = {"shop"}


def build_help_embed(channels: dict[str, str | None], is_mod: bool, launched: bool = True) -> discord.Embed:
    """The bot's only front door. ``channels`` maps a feature key to its channel mention.

    A feature whose key is missing or ``None`` is not set up, and is left out entirely.
    """
    embed = discord.Embed(
        title="🤖 What I can do",
        description="Everything below is a slash command — type `/` and Discord will autocomplete.",
        color=discord.Color.blurple(),
    )

    for key, title, lines in CONFIGURABLE:
        if key in LAUNCH_ONLY and not launched:
            continue
        if key in NO_CHANNEL:
            embed.add_field(name=title, value="\n".join(lines), inline=False)
            continue
        mention = channels.get(key)
        if not mention:
            continue
        embed.add_field(name=title, value="\n".join([*lines, f"→ {mention}"]), inline=False)

    for key, title, lines in ALWAYS:
        mention = channels.get(key) if key else None
        value = "\n".join([*lines, f"→ {mention}"]) if mention else "\n".join(lines)
        embed.add_field(name=title, value=value, inline=False)

    if is_mod:
        embed.add_field(name="🛠️ Moderator", value="\n".join(MODERATION), inline=False)

    return embed
