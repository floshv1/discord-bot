# Cogs Reference

---

## Logs Cog (`bot/cogs/logs/cog.py`)

Listens to Discord gateway events and posts a compact color-coded embed to `LOG_CHANNEL_ID` for each one.

> **Single-guild filtering:** the bot is designed for one server (`GUILD_ID`). Every listener ignores
> events from any other guild it happens to share (e.g. a test server), so they never leak into the log
> channel. The voice cog applies the same `GUILD_ID` filter to session tracking.

### Embed format

```
┃ [color] Action Title — context details
                         timestamp (footer)
```

One embed per event. All details on a single description line. Timestamp is Discord's native embed timestamp.

### Color legend

| Color | Category |
|---|---|
| Light Grey | Message sent |
| Yellow | Message edited |
| Orange | Message deleted / bulk delete |
| Blue | Voice joined |
| Dark Blue | Voice left / moved / muted / deafened |
| Green | Member joined |
| Red | Member left |
| Dark Red | Member banned |
| Teal | Member unbanned / thread events |
| Purple | Role added/removed, nickname changed |
| Blurple | Channel created/deleted/renamed |
| Light Grey | Invite created/deleted |

### Events handled

**Messages**

| Event | Embed |
|---|---|
| `on_message` | Message Sent — channel, author, content preview |
| `on_message_edit` | Message Edited — channel, author, before → after |
| `on_message_delete` | Message Deleted — channel, author, content preview |
| `on_bulk_message_delete` | Bulk Delete — channel, count |

**Voice**

| Event | Embed |
|---|---|
| `on_voice_state_update` | Voice Joined / Left / Moved / State — member + channel(s) |

**Members**

| Event | Embed |
|---|---|
| `on_member_join` | Member Joined — mention, ID, account age in days |
| `on_member_remove` | Member Left — mention, ID |
| `on_member_ban` | Member Banned — mention, ID |
| `on_member_unban` | Member Unbanned — mention, ID |
| `on_member_update` | Nickname Changed / Role Added / Role Removed |

**Server Structure**

| Event | Embed |
|---|---|
| `on_guild_channel_create` | Channel Created |
| `on_guild_channel_delete` | Channel Deleted |
| `on_guild_channel_update` | Channel Renamed (name change only) |
| `on_guild_role_create` | Role Created |
| `on_guild_role_delete` | Role Deleted |
| `on_guild_role_update` | Role Renamed (name change only) |
| `on_invite_create` | Invite Created — URL, inviter, max uses |
| `on_invite_delete` | Invite Deleted — URL |
| `on_thread_create` | Thread Created — thread + parent channel |
| `on_thread_delete` | Thread Deleted — name + parent channel |
| `on_thread_update` | Thread Archived / Unarchived |

---

## Moderation Cog (`bot/cogs/moderation/cog.py`)

All commands are slash commands. Every action writes a row to the `mod_actions` table and posts an embed to `LOG_CHANNEL_ID`.

### Commands

| Command | Permission | Description |
|---|---|---|
| `/kick <user> [reason]` | Kick Members | Kicks the user from the server |
| `/ban <user> [reason] [delete_days]` | Ban Members | Bans the user; optionally deletes recent messages (0–7 days) |
| `/unban <user_id> [reason]` | Ban Members | Unbans a user by their Discord ID |
| `/timeout <user> <duration> <reason>` | Kick Members | Applies a Discord timeout for `duration` minutes |
| `/warn <user> <reason>` | Kick Members | Records a warning in the DB and DMs the user |
| `/history <user>` | Kick Members | Shows the last 10 mod actions for the user |
| `/clear <amount> [user]` | Manage Messages | Deletes up to `amount` messages (1–100); optional `user` filter deletes only that member's messages |

### Log embed colors

| Action | Color |
|---|---|
| kick | Red |
| ban | Dark Red |
| unban | Teal |
| timeout | Orange |
| warn | Yellow |

---

## Voice Cog (`bot/cogs/voice/cog.py`)

Tracks time spent in voice channels per user and maintains two auto-updating pinned leaderboards: one for the rolling 7-day window and one for all-time totals.

### Behavior

- On **cog load** (after bot ready): closes any orphaned open sessions left from before a restart, then opens fresh sessions for all members currently in voice channels
- On **voice state change**: opens a session row on join, closes it on leave; moves (channel switch) close the old session and open a new one; mute/deafen events are ignored
- **Daily at midnight Paris time**: edits both pinned leaderboard messages in the channel set by `/setup voice`

### Commands

| Command | Permission | Description |
|---|---|---|
| `/setup voice <channel>` | Manage Guild | Posts the two pinned leaderboard messages in the channel and records the channel + message IDs in the DB. Safe to re-run — deletes the old messages first. |

### Leaderboard format

Top 10 members by total seconds. Duration shown as `Xh YYm` (or `Zm` if under one hour).

```
#1 username — 12h 34m
#2 username — 8h 02m
…
```

- **Weekly** (`🎙️ Top Vocal — 7 derniers jours`): sums all session time where `started_at > NOW() - 7 days`, including any currently open sessions
- **All-time** (`🏆 Top Vocal — Tout temps`): sums all completed sessions (`ended_at IS NOT NULL`)

### Notes

- Message IDs are stored in the `voice_leaderboard` table; the bot always edits the same messages rather than posting new ones
- Until `/setup voice` is run the cog still tracks sessions — only the embed updates are skipped

---

## Customs Cog (`bot/cogs/customs/`)

LoL 5v5 customs. A signup card replaces the group's poll; **lol-amis** builds the teams and keeps
players, links, ratings and games. Needs `LOLAMIS_URL` and `/setup customs #channel [@role]`.

| Command | Who | Description |
|---------|-----|-------------|
| `/custom lancer heure:21h` | anyone | Opens signup for a fixed time |
| `/custom lancer creneaux:20h 21h 22h` | anyone | Opens a slot vote (2–5 slots); the first to 10 wins, or a voter validates one |
| `/custom lien [membre]` | anyone (mod for `membre`) | Links / relinks a Discord account to a lol-amis player |
| `/custom classement [tri]` | anyone | Ranking picture (note, wins, KDA or MVP) with streaks, duos and records |
| `/custom stats [membre]` | anyone | A player's card: results per lane, champions, last games |
| `/custom corriger partie gagnant` | Manage Messages | Fixes a winner, or retries sending it to lol-amis |

**Who can press what.** Anyone signed up (waiting list included), the organiser and mods run the evening:
teams, swap, replace, guest, winner, next game. A slot under 10 votes is validated by one of its voters, the
organiser or a mod. Cancel and 🏁 Fin de soirée stay with the organiser and mods. The card shows the last action.

- **Vote**: every slot lists its voters; 🚫 Pas dispo removes your votes and lists you apart.
- **Signup**: ✋ Je joue · 🚪 Me retirer · ➕ Invité (player without Discord) · ⚔️ Générer (at 10).
- **Game under way**: 🏆 Bleu/Rouge gagne · 🔄 Regénérer · 🔀 Échanger · 🔁 Remplacer · ✋ Je joue (waiting list).
- **Between games**: ▶️ Partie suivante · ↩️ Corriger (flips the winner until the next game) · 🔁 Remplacer.

**Formats**, asked before each game: ⚖️ Équilibré (lol-amis) · 👑 Capitaines (picks 1-2-2-2-1, player and lane;
the captain plays the lane left; stored in `customs.draft`, so it survives a restart) · 🎲 Hasard · 🔄 Revanche (same
ten, sides swapped). Rematches form a series, whose score follows the teams. Every format counts in lol-amis.

A replacement takes the signup row of the player who leaves, so also their rank. Over 10 = waiting list, in
signup order. The first signup opens a **private thread** (`customs.thread_id`) holding only the organiser and the
signed-up members; it follows signups, withdrawals and replacements, takes the reminder, and is archived at the end.
Without the thread permissions the custom runs as before. One open custom per guild; a reminder pings the ten 15 min before; a forgotten
custom expires 6 h after its time (24 h after creation if it never got one).

## LoLdle Cog (`bot/cogs/loldle/`)

One champion a day (midnight Europe/Paris), guessed privately. `/setup loldle #channel` posts the pinned board and
chooses where the public game posts and the midnight recap go; the game itself works without it.

| Command | Who | Description |
|---------|-----|-------------|
| `/loldle champion:…` | anyone | Submit a guess (unlimited, private) |
| `/loldle` | anyone | Show your grid and hints |
| `/setup loldle <channel>` | Manage Server | Post the pinned board |

Clues: position, class, range, resource, region, gender, damage (AD/AP/Hybride), species, year. Gender, damage,
species, positions, regions and year come from `scripts/loldle_traits.csv` (derived from OolaaPleur/loldel, MIT). After 3 guesses, hints can be bought in order: ability icon
100 🪙, splash crop 150 🪙, first letter 200 🪙. Coins go to the house; each hint adds +1 to the score. The board ranks by
average score over 30 days (minimum 5 solved), shows DNFs and streaks. Each member's first guess of the day posts a
**"X joue au LoLdle"** message with a picture of their colours (never a champion), edited as they play (at most once
every 5 s) and switched to "a trouvé" on a win or "n'a pas trouvé" at midnight. At midnight a recap (no ping) gives
the server's streak (days in a row with at least one winner), yesterday's champion, the players grouped by tries with
👑 on the best, and a picture of everyone's grid; at 09:00 a short message pings yesterday's players who haven't played yet today, and replaces the previous one.

`/loldle` with no argument opens the **Activity** (a live board inside Discord) when one is configured and reachable,
and shows the private card otherwise (no configuration, container down, or Discord refusing the launch). The pinned
board message carries two buttons: **🎯 Jouer** (same as `/loldle`: Activity, else card) and **Version texte** (always
the private card). Both front ends call the same service, so a guess made in one shows in the other, and a win is
announced once, by the bot.

## Birthday Cog (`bot/cogs/birthday/cog.py`)

Members register their birthday once. Two pinned embeds update daily and the bot sends birthday wishes at midnight Paris time.

### Setup

Run `/setup birthday <channel> [announce_channel]` — the bot posts both pinned embeds in `<channel>` and records the channel + message IDs in the DB. `announce_channel` is where the midnight wishes go; it defaults to the same channel.

### Commands

| Command | Permission | Description |
|---|---|---|
| `/birthday set <day> <month> <year>` | — | Registers or updates your birthday. Immediately refreshes both pinned embeds. |
| `/birthday delete` | — | Removes your birthday from the DB and refreshes both embeds |
| `/birthday list` | — | Ephemeral embed showing all upcoming birthdays sorted by next occurrence |
| `/setup birthday <channel> [announce_channel]` | Manage Guild | Posts the two pinned embeds and stores the channels + message IDs. Safe to re-run — deletes the old messages first. |

### Pinned embeds

| Embed | Title | Color | Content |
|---|---|---|---|
| Upcoming | 🎉 Anniversaires à venir | Blue | All registered birthdays sorted by days until next occurrence |
| This month | 📅 Anniversaires de \<mois\> | Purple | Only birthdays in the current calendar month, sorted by day |

Each field shows: `DD/MM (N ans) • dans X jours` or `aujourd'hui 🎂`.

### Automatic behavior

- **On cog load**: both embeds refresh immediately (so they're correct after a bot restart)
- **Daily at midnight Paris time**: both embeds refresh, then the bot checks for today's birthdays and posts a wish to the announce channel. The day is *claimed* in `birthday_announcements`, so a bot that was down over midnight still catches the day up, and a restart can't wish twice.

### Notes

- Birthdays are stored per `user_id` — a user has at most one entry across all guilds
- Until `/setup birthday` is run, embed updates and midnight wishes are skipped; the commands still work

---

**Streak freeze** (shop consumable, 800 🪙, at most 3): once a Paris day is over, a member who held a streak, did not
win and owns one spends it automatically (`bot/cogs/loldle/freezes.py`, DM sent). The frozen day keeps the streak and
its bonus going but pays nothing and is not a result. **Collection**: every champion found since the launch of
season 1, gold when found in 3 tries or fewer (`bot/cogs/loldle/collection.py`, upserted after each win and on
connect); shown by the **Collection** button under `/profil`. Splash arts used as profile backgrounds are cached in
`data/splash` (the `bot_data` volume).

## Shop Cog (`bot/cogs/shop/`)

Spends floshcoins on cosmetics; closed (« La boutique ouvre avec la grande mise à jour. ») while no season is open.
Catalogue in `catalog.py`: 8 name colours (2 000) and 4 premium (6 000) as Discord roles, 12 titles (1 000), 6 frames
(3 000), 8 backgrounds (1 500), the accent colour (800), badge slots 4 and 5 (1 500 / 3 000), streak freeze (800).

| Command | Who | Description |
|---------|-----|-------------|
| `/boutique` | anyone | Catalogue by category, 5 per page, a price button each (greyed when unaffordable or owned) |
| `/profil-modifier` | anyone | The fitting room limited to owned items, plus the badge menu |
| `/donner membre: montant:` | anyone | Give coins: 100 minimum, 5 000 a day, 5 % tax for the house paid by the giver |
| `/boutique-admin inventaire\|donner-objet\|retirer-objet\|rembourser` | Administrator | Inventories; grant for free, take back, refund (`shop_refund:<key>`) |
| `/setup boutique` | Manage Server | Create the 12 « Couleur · … » roles just under the bot's role |

**Fitting room** (« Cabine d'essayage »): menus for background (catalogue + the 15 latest champions of the LoLdle
collection, then a search), frame, title, colour, accent; nothing is debited while trying. Every choice
redraws the real `/profil` card (one render every 3 s per member, the last choice wins). « Acheter le tout et appliquer » buys only the
missing items in one transaction (`service.checkout`, wallet locked, the colour role delivered inside it: a refused
role rolls back), « Offrir… » buys them for another member. `/profil` wears the equipped style; the name colour is the
Discord role.

## Achievements Cog (`bot/cogs/achievements/`)

25 achievements (`catalog.py`, design § 5), counted since the launch of season 1, paid once each
(`achievement:<key>` in the ledger) and announced in DM. Checked in the background after the events that can unlock
them (`service.poke`: paying message, LoLdle win, bet settled, custom ended, purchase, gift) and by a sweep of
everyone at 04:00 Paris; on Mondays that sweep also notes the previous week's voice top 3 (« Podium »). Hidden ones
show « ??? » under the **Succès** button of `/profil`. Unlocked achievements and past seasons are badges, worn from
`/profil-modifier` (3 slots, up to 5 with the shop's slots).

## Setup Cog (`bot/cogs/setup/cog.py`)

Admin-only `/setup` group that initializes the message-based features (posts their entry-point /
panel messages and records the message IDs in the DB so they persist across restarts).

| Command | Permission | Description |
|---|---|---|
| `/setup voice <channel>` | Manage Guild | Posts the two voice-leaderboard messages in the channel |
| `/setup birthday <channel> [announce_channel]` | Manage Guild | Posts the two birthday embeds; wishes go to `announce_channel` (defaults to the same) |
| `/setup betting <channel> [staff_channel]` | Manage Guild | Sets where betting cards are posted; settlement recaps (with *who* settled each market) go to `staff_channel`, and nowhere if it is omitted |

Each command is safe to re-run — it reposts the message and updates the stored ID.
