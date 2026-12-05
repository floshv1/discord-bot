-- /setup boutique salon: the shop window (catalogue picture + buttons), edited in place.
ALTER TABLE shop_config ADD COLUMN IF NOT EXISTS showcase_channel_id BIGINT;
ALTER TABLE shop_config ADD COLUMN IF NOT EXISTS showcase_message_id BIGINT;
