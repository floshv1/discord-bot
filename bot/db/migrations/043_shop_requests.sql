-- Lot 3b: requests checked by a moderator (custom title, custom role, featured post).
CREATE TABLE IF NOT EXISTS shop_requests (
    id               BIGSERIAL PRIMARY KEY,
    guild_id         BIGINT      NOT NULL,
    user_id          BIGINT      NOT NULL,
    kind             TEXT        NOT NULL CHECK (kind IN ('title', 'role', 'feature')),
    content          JSONB       NOT NULL,
    amount           INTEGER     NOT NULL,
    status           TEXT        NOT NULL DEFAULT 'pending'
                     CHECK (status IN ('pending', 'accepted', 'refused', 'expired')),
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at       TIMESTAMPTZ NOT NULL,
    staff_channel_id BIGINT,
    staff_message_id BIGINT,
    decided_by       BIGINT,
    decided_at       TIMESTAMPTZ,
    reason           TEXT
);
-- One pending request per member and per kind.
CREATE UNIQUE INDEX IF NOT EXISTS shop_requests_one_pending
    ON shop_requests (guild_id, user_id, kind) WHERE status = 'pending';
CREATE INDEX IF NOT EXISTS shop_requests_due ON shop_requests (expires_at) WHERE status = 'pending';

-- The text of an accepted custom title (the item itself is `title:perso` in shop_inventory).
CREATE TABLE IF NOT EXISTS shop_custom_titles (
    guild_id BIGINT NOT NULL,
    user_id  BIGINT NOT NULL,
    text     TEXT   NOT NULL,
    PRIMARY KEY (guild_id, user_id)
);

-- The Discord role created for an accepted custom role, one per member.
CREATE TABLE IF NOT EXISTS shop_custom_roles (
    guild_id BIGINT NOT NULL,
    user_id  BIGINT NOT NULL,
    role_id  BIGINT NOT NULL,
    PRIMARY KEY (guild_id, user_id)
);

ALTER TABLE shop_config ADD COLUMN IF NOT EXISTS staff_channel_id BIGINT;
ALTER TABLE shop_config ADD COLUMN IF NOT EXISTS vitrine_channel_id BIGINT;
