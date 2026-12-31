-- Shop, profile style, LoLdle collection and freezes, achievements (grande MAJ, lot 2).
-- None of these is touched by a season launch or finish: purchases, collection and achievements
-- are kept from one season to the next, only the balance goes back to zero.

CREATE TABLE IF NOT EXISTS shop_inventory (
    guild_id    BIGINT NOT NULL,
    user_id     BIGINT NOT NULL,
    item_key    TEXT NOT NULL,
    quantity    INT NOT NULL DEFAULT 1 CHECK (quantity >= 0),
    acquired_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    gifted_by   BIGINT,
    PRIMARY KEY (guild_id, user_id, item_key)
);

-- What the member wears. Catalogue keys (bg:ocean, frame:neon…) or splash:<champion id>.
CREATE TABLE IF NOT EXISTS profile_style (
    guild_id   BIGINT NOT NULL,
    user_id    BIGINT NOT NULL,
    background TEXT,
    frame      TEXT,
    title      TEXT,
    color      TEXT,
    accent     TEXT,
    badges     TEXT[] NOT NULL DEFAULT '{}',
    PRIMARY KEY (guild_id, user_id)
);

CREATE TABLE IF NOT EXISTS shop_config (
    guild_id       BIGINT PRIMARY KEY,
    color_role_ids JSONB NOT NULL DEFAULT '{}'  -- colour key → Discord role id
);

-- A day saved by a streak freeze: counts for streaks, never pays, never enters the collection.
CREATE TABLE IF NOT EXISTS loldle_freezes (
    guild_id BIGINT NOT NULL,
    user_id  BIGINT NOT NULL,
    day      DATE NOT NULL,
    PRIMARY KEY (guild_id, user_id, day)
);

CREATE TABLE IF NOT EXISTS loldle_collection (
    guild_id    BIGINT NOT NULL,
    user_id     BIGINT NOT NULL,
    champion_id TEXT NOT NULL,
    first_day   DATE NOT NULL,
    gold        BOOLEAN NOT NULL DEFAULT FALSE,  -- found in 3 tries or fewer at least once
    PRIMARY KEY (guild_id, user_id, champion_id)
);

CREATE TABLE IF NOT EXISTS achievements (
    guild_id    BIGINT NOT NULL,
    user_id     BIGINT NOT NULL,
    key         TEXT NOT NULL,
    unlocked_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (guild_id, user_id, key)
);

-- Top 3 of the weekly voice podium, noted every Monday: the « Podium » achievement reads it.
CREATE TABLE IF NOT EXISTS achievements_podium (
    guild_id BIGINT NOT NULL,
    week     DATE NOT NULL,
    user_id  BIGINT NOT NULL,
    PRIMARY KEY (guild_id, week, user_id)
);

-- Paying message minutes since launch, never reset (achievements « Premiers mots » … « Pilier du chat »).
ALTER TABLE xp_members ADD COLUMN IF NOT EXISTS message_minutes BIGINT NOT NULL DEFAULT 0;
