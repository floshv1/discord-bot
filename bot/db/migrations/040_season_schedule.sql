-- /saison-admin programmer: the bot opens the first season by itself at this time.
CREATE TABLE IF NOT EXISTS season_schedule (
    guild_id     BIGINT PRIMARY KEY,
    launch_at    TIMESTAMPTZ NOT NULL,
    scheduled_by BIGINT NOT NULL
);
