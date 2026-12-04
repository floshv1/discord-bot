-- Levels and seasons (grande MAJ, lot 1). Nothing earns XP until a season is opened by
-- /saison-admin lancer, so shipping this migration changes nothing on its own.

CREATE TABLE IF NOT EXISTS seasons (
    id         BIGSERIAL PRIMARY KEY,
    guild_id   BIGINT NOT NULL,
    number     INT NOT NULL,
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ended_at   TIMESTAMPTZ,
    UNIQUE (guild_id, number)
);
-- At most one open season per guild: a second /saison-admin lancer racing the first fails here.
CREATE UNIQUE INDEX IF NOT EXISTS seasons_one_open ON seasons (guild_id) WHERE ended_at IS NULL;

CREATE TABLE IF NOT EXISTS xp_members (
    guild_id           BIGINT NOT NULL,
    user_id            BIGINT NOT NULL,
    season_xp          BIGINT NOT NULL DEFAULT 0,
    global_xp          BIGINT NOT NULL DEFAULT 0,
    last_message_xp_at TIMESTAMPTZ,
    PRIMARY KEY (guild_id, user_id)
);
CREATE INDEX IF NOT EXISTS xp_members_season ON xp_members (guild_id, season_xp DESC);
CREATE INDEX IF NOT EXISTS xp_members_global ON xp_members (guild_id, global_xp DESC);

-- Paying voice minutes per Paris day, in the database so a restart mid-evening does not hand out
-- a fresh two "full" hours.
CREATE TABLE IF NOT EXISTS xp_voice_days (
    guild_id BIGINT NOT NULL,
    user_id  BIGINT NOT NULL,
    day      DATE NOT NULL,
    minutes  INT NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id, day)
);

-- Frozen at the end of each season: the souvenir badge and the Wrapped read it.
CREATE TABLE IF NOT EXISTS season_results (
    guild_id BIGINT NOT NULL,
    season   INT NOT NULL,
    user_id  BIGINT NOT NULL,
    level    INT NOT NULL,
    rank     INT NOT NULL,
    xp       BIGINT NOT NULL,
    PRIMARY KEY (guild_id, season, user_id)
);

CREATE TABLE IF NOT EXISTS levels_config (
    guild_id             BIGINT PRIMARY KEY,
    announce_channel_id  BIGINT,
    excluded_channel_ids BIGINT[] NOT NULL DEFAULT '{}',
    role_ids             JSONB NOT NULL DEFAULT '{}',
    private              BOOLEAN NOT NULL DEFAULT FALSE
);

-- Level rewards, LoLdle wins and birthdays are paid once per ledger reason: this lookup is hot.
CREATE INDEX IF NOT EXISTS idx_currency_transactions_reason ON currency_transactions (reason, user_id);
