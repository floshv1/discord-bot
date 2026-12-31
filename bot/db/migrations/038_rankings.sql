-- #classements: the three hourly boards (season XP podium, weekly voice podium, text tops).
CREATE TABLE IF NOT EXISTS rankings_config (
    guild_id         BIGINT PRIMARY KEY,
    channel_id       BIGINT NOT NULL,
    xp_message_id    BIGINT,
    voice_message_id BIGINT,
    text_message_id  BIGINT
);
