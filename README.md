# Discord Bot

[![CI](https://github.com/floshv1/discord-bot/actions/workflows/ci.yml/badge.svg)](https://github.com/floshv1/discord-bot/actions/workflows/ci.yml)

An all-in-one bot for a small community of friends: daily games, League of Legends customs, levels and a
cosmetic shop, betting, music, moderation. Python 3.12, discord.py, PostgreSQL and Lavalink, deployed with Docker.

The bot speaks **French** to its members (a few older commands are still in English) and serves **one server
only**: it ignores events from any other.

![Teams of a custom game](docs/images/custom-teams.png)

## Features

**Play**
- **LoLdle** — one champion a day, guessed privately, with streaks, hints, a midnight recap and an optional
  [Discord Activity](activity/)
- **LoL customs** — signups and slot votes, balanced / captains / random / rematch teams, substitutions, rankings
  and player cards. Needs a separate `lol-amis` service, which holds players, ratings and games; without it, this
  feature is off
- **Betting** — pooled bets on football and esports matches, or on anything members open

**Progress**
- **Levels and seasons** — XP from messages and voice, role rewards, achievements, `/profil` card
- **Shop** — name colours, titles, frames, backgrounds and limited editions, with a fitting room; what members buy
  shows on every picture the bot draws
- **Rankings, birthdays and a yearly Wrapped**

**Run the server**
- **Music** — YouTube and Spotify links through Lavalink, queue, autoplay, lyrics
- **Moderation** — kick, ban, timeout, warnings, and their history
- **Audit log** — messages, members, voice, roles, channels and invites
- **Dashboard** — a small FastAPI + Next.js admin interface

<details>
<summary>Another picture: the customs ranking</summary>

![Customs ranking](docs/images/custom-ranking.png)

</details>

## Quick start

You need Docker and a [Discord application](https://discord.com/developers/applications) with its bot token and the
privileged intents listed in [docs/configuration.md](docs/configuration.md#privileged-intents).

```bash
cp .env.dev.example .env.dev   # bot token, server id, log channel id, a database password
docker compose -f compose.dev.yml --env-file .env.dev up --build
```

This builds the bot and starts it with its own PostgreSQL and Lavalink. Migrations run on startup. Then, in Discord,
each feature gets its channel with a `/setup …` command.

`compose.yml` is the production stack: it pulls prebuilt images and expects the network of the `lol-amis` stack. See
[docs/deployment.md](docs/deployment.md).

## Project structure

```
bot/
├── cogs/          one folder per feature (commands, database access, texts, pictures)
├── core/          bot class, configuration, shared Discord helpers
├── db/migrations/ numbered .sql files, applied in order on startup
└── render/        Pillow drawing helpers shared by every picture
activity/          LoLdle as a Discord Activity (aiohttp + React)
dashboard/         admin interface (FastAPI + Next.js)
lavalink/          Lavalink image with yt-dlp
scripts/           data maintenance
tests/             pytest
```

## Documentation

- [Configuration](docs/configuration.md) — environment variables and how to get them
- [Deployment](docs/deployment.md) — Docker Compose, development environment, Komodo
- [Cogs reference](docs/cogs.md) — commands and behaviour of each feature
- [YouTube playback](docs/youtube-playback.md) — why Lavalink goes through yt-dlp

## Development

```bash
uv sync
uv run pytest
uv run ruff check . && uv run ruff format .
git config core.hooksPath .githooks   # optional: the same checks before every push
```

CI runs lint, tests, a dependency audit and the image builds on every pull request to `main`.

## Credits

- Part of the LoLdle data comes from [OolaaPleur/loldel](https://github.com/OolaaPleur/loldel) (MIT, see
  [scripts/loldle_traits.LICENSE](scripts/loldle_traits.LICENSE)).
- This project isn't endorsed by Riot Games and doesn't reflect the views or opinions of Riot Games or anyone
  officially involved in producing or managing Riot Games properties. Riot Games, and all associated properties are
  trademarks or registered trademarks of Riot Games, Inc.

## License

[MIT](LICENSE). Riot Games names and artwork are not covered by it.
