# Deployment

---

## Docker Compose (local)

The `compose.yml` at the project root is the production stack: bot, PostgreSQL, Lavalink, LoLdle Activity and dashboard,
from prebuilt images. It joins the external network `lolamis_net`, created by the `lol-amis` stack
([below](#lol-customs-lol-amis)); without that stack, create it once with `docker network create lolamis_net`.
To try the bot, use the [development environment](#development-environment) instead.

```bash
docker compose up -d
```

The bot waits for Postgres to pass its healthcheck before starting. Migrations are applied automatically on first startup.

**Stop:**
```bash
docker compose down
```

**Stop and wipe the database volume:**
```bash
docker compose down -v
```

> `compose.yml` is the production stack and pulls prebuilt images from GHCR. To run **your local
> code** instead, use the development environment below.

---

## Development environment

`compose.dev.yml` builds the bot from local source and runs it against its **own** Postgres +
Lavalink, fully isolated from production (separate Docker project name, network, and database
volume). It reads its variables from `.env.dev` so the dev/test bot uses a **different token** —
Discord allows only one gateway connection per token, so this avoids clashing with the production bot.

### One-time setup

1. Create a **separate** Discord application + bot token at
   [discord.com/developers/applications](https://discord.com/developers/applications) and invite it to a
   **test server**. (Reusing the production token would make the two bots disconnect each other.)
2. Copy the dev env template and fill it in:
   ```bash
   cp .env.dev.example .env.dev
   ```
   Set `DISCORD_TOKEN` (test bot), `GUILD_ID` (test server), `LOG_CHANNEL_ID` (a channel in the test
   server) and `POSTGRES_PASSWORD`. `.env.dev` is gitignored.

### Run

```bash
docker compose -f compose.dev.yml --env-file .env.dev up --build   # start (builds local code)
docker compose -f compose.dev.yml --env-file .env.dev down          # stop
docker compose -f compose.dev.yml --env-file .env.dev down -v       # stop + wipe the dev DB
```

The dev Postgres is exposed on `127.0.0.1:5433` (not 5432) so it never clashes with a local
production database. Migrations apply automatically on startup, just like production.

### Run tests / lint locally (no Docker)

```bash
uv run ruff check .   # lint
uv run pytest         # tests
```

---

## Komodo

Komodo manages the production deployment. It reads `compose.yml` directly from the repository.

### Setup

1. **Push your repo** to GitHub or Gitea (without `.env` — it's gitignored).

2. **Create a Stack in Komodo:**
   - Set the repo URL and branch
   - Set the compose file path to `compose.yml`

3. **Set environment variables** in Komodo's stack environment section:

   | Variable | Value |
   |---|---|
   | `DISCORD_TOKEN` | Your bot token |
   | `POSTGRES_PASSWORD` | A strong random password |
   | `GUILD_ID` | Your Discord server ID |
   | `LOG_CHANNEL_ID` | Your log channel ID |
   | `LAVALINK_PASSWORD` | `openssl rand -hex 32` |

   `LAVALINK_PASSWORD` is **required** — `compose.yml` uses `${VAR:?}` for it, so the stack
   refuses to come up rather than shipping a default secret.

   Komodo injects these at deploy time. `DATABASE_URL` is built automatically inside `compose.yml` — you do not need to set it separately.

4. **Deploy** from Komodo's UI. On each new deploy, Komodo pulls the latest commit, rebuilds the bot image, and restarts the stack.


### YouTube (yt-dlp)

The `lavalink` service is **built, not pulled**: it is stock Lavalink plus a `yt-dlp` binary,
which LavaSrc's `ytdlp` source executes. There is no API key, no account and no token to
rotate.

The one operational duty is keeping yt-dlp current. It is fetched at image build time, so a
**rebuild is the update** — `docker compose build --no-cache lavalink && docker compose up -d
lavalink`, or just redeploy from Komodo. If YouTube playback ever starts failing across the
board, that rebuild is the first thing to try: yt-dlp usually ships a fix within days.

To see which yt-dlp and Deno versions a running image carries (Deno is the JavaScript runtime
yt-dlp needs for YouTube): `docker compose exec lavalink cat /opt/versions.txt`. Background and
history: [youtube-playback.md](youtube-playback.md).

### LoL customs (lol-amis)

`/custom` builds teams by calling **lol-amis** (`team-generator/lol-amis`, a separate repo), which runs
as **its own Komodo stack** from that repo's `compose.yml`. Order matters:

0. **The image comes from CI**, like the bot's: a push touching `lol-amis/**` in the
   team-generator repo (branch `master`) runs its tests, then pushes `ghcr.io/floshv1/lol-amis:latest` (+ a sha tag).
   The Komodo stack *pulls* it — don't enable "build" there. Roll back by setting `LOLAMIS_TAG` to
   a sha in the stack env.
1. **Deploy the lol-amis stack first.** It creates the `lolamis_net` network; the bot stack joins
   it as `external`, and an external network that does not exist stops the *whole* bot stack
   (music included) from starting.
2. **Move the data once:** on the PC, lol-amis → Réglages → exporter une sauvegarde; on the server
   UI (`http://127.0.0.1:8010`, through your usual access to the host) → restaurer. The backup
   holds the Riot/Anthropic keys — keep the file private and delete it afterwards.
3. Redeploy the bot. `LOLAMIS_URL` defaults to `http://lol-amis:8000`; set it to an empty value
   to turn customs off.
4. In Discord: `/setup customs #salon @rôle`.

lol-amis has **no authentication** and `/api/backup` returns its API keys: its port is published on
`127.0.0.1` only and must stay that way. If you reach the UI through another address, add it to
`LOLAMIS_EXTRA_ORIGINS` in the lol-amis stack, or writes are refused (403).

The "import from the League client" button only works where the League client runs (the PC).

### Auto-deploy (GitOps)

Komodo polls GHCR directly — no webhook, no Tailscale exposure needed.

```
git push main
    └─► CI: lint → test → security → docker push → ghcr.io/floshv1/discord-bot:latest
                                                              ▲
                                              Komodo polls GHCR periodically
                                                              │
                                                    new image detected
                                                              │
                                                    Stack redeploy
```

**One-time setup in Komodo UI:**

1. Open your Stack → **Webhooks / Auto Redeploy** section
2. Enable **Auto Redeploy** (Komodo will poll GHCR for changes on `latest`)
3. Set the polling interval (e.g. 1 minute)

No GitHub secrets needed. Komodo initiates all outbound connections.

### Development stack (branch `dev`)

A **second, separate** Komodo stack can run the `dev` branch for testing, fully isolated from
production. Unlike the production stack (which pulls prebuilt `:latest` images), the dev stack
**builds the image from source** via `compose.dev.yml` (`build: .`) — so it always runs the exact
code on `dev`, and **nothing in the production pipeline (`ci.yml`, `compose.yml`) is touched**.
Pushing `dev` does not trigger CI (CI runs on `main` only), so no image is ever published.

**One-time setup in Komodo UI:**

1. **Create a new Stack** (separate from the production one).
2. Point it at this repo, **branch `dev`**, **compose file `compose.dev.yml`**.
3. **Set environment variables** in the stack (the Komodo equivalent of `.env.dev`):

   | Variable | Value |
   |---|---|
   | `DISCORD_TOKEN` | Token of a **dedicated TEST bot** (never the production token) |
   | `POSTGRES_PASSWORD` | Any value (the dev DB is isolated) |
   | `GUILD_ID` | Your **test** server ID |
   | `LOG_CHANNEL_ID` | A channel ID in the **test** server |

   Optional: `LOG_IGNORED_CHANNEL_IDS`, `LOG_MUTED_EVENTS`, `FOOTBALL_DATA_API_KEY`,
   `PANDASCORE_API_KEY`, `LAVALINK_PASSWORD`, `SPOTIFY_CLIENT_ID` + `SPOTIFY_CLIENT_SECRET`
   (both, or Spotify links don't resolve — see below). `DATABASE_URL` is built inside the compose file.
   Feature channels (voice, birthday, betting, customs, shop…) are set in Discord
   with `/setup <feature> <channel>`, not in the environment.

4. **Deploy.** Because `compose.dev.yml` declares `build: .`, Komodo builds the bot image from the
   `dev` branch on deploy (no GHCR pull). **Do not enable GHCR auto-redeploy** for this stack — it has
   no published image to poll. To test new code, **redeploy the stack** (Komodo re-clones `dev` and
   rebuilds), or enable a git poll/webhook on `dev` to automate it.

**Isolation guarantees:**

- Separate Compose project (`discord-bot-dev`) and database volume (`pgdata_dev`) — the dev DB can
  never touch production data. The dev Postgres is exposed on `127.0.0.1:5433` (not 5432).
- **Use a separate TEST bot token.** Discord allows only one gateway connection per token, so reusing
  the production token would make the two bots disconnect each other.
- The dev stack runs its own Postgres + Lavalink alongside production. Stop it when not testing to
  free resources.

---

## Database

PostgreSQL runs in the `db` service defined in `compose.yml`. Data is stored in a named Docker volume (`pg_data`) and survives container restarts.

All tables are created automatically by the migrations in `bot/db/migrations/` when the bot starts for the first time. Migration files are applied in alphabetical order as a single transaction.
Those files are the reference for the schema.
