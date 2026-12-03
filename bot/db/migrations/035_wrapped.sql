-- Wrapped: one frozen snapshot per year, so every member reads stable numbers and ranks.
CREATE TABLE IF NOT EXISTS wrapped_stats (
    guild_id  BIGINT NOT NULL,
    year      INT NOT NULL,
    user_id   BIGINT NOT NULL,
    stats     JSONB NOT NULL,
    PRIMARY KEY (guild_id, year, user_id)
);

CREATE TABLE IF NOT EXISTS wrapped_runs (
    guild_id          BIGINT NOT NULL,
    year              INT NOT NULL,
    period_end        TIMESTAMPTZ NOT NULL,  -- kept on a recompute: the year ends at the release
    computed_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    summary           JSONB NOT NULL DEFAULT '{}'::jsonb,
    recap_channel_id  BIGINT,
    recap_message_id  BIGINT,
    PRIMARY KEY (guild_id, year)
);
