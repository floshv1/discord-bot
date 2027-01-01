-- Customs: a private thread per evening, holding only its players.
-- thread_members is who the bot added, so that only the changes are sent to Discord.
ALTER TABLE customs ADD COLUMN IF NOT EXISTS thread_id BIGINT;
ALTER TABLE customs ADD COLUMN IF NOT EXISTS thread_members BIGINT[] NOT NULL DEFAULT '{}';
