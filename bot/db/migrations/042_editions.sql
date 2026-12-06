-- Lot 3a: each limited edition is announced once per server, when its window opens.
CREATE TABLE IF NOT EXISTS shop_editions_announced (
    guild_id     BIGINT NOT NULL,
    edition      TEXT NOT NULL,
    announced_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (guild_id, edition)
);
