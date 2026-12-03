-- A forum betting channel has one pinned « Programme » post instead of a board per category channel.
ALTER TABLE betting_config ADD COLUMN IF NOT EXISTS board_message_id BIGINT;
