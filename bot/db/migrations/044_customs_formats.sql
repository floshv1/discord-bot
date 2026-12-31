-- Customs: an evening any signed-up member can run, slot votes with names, team formats and rematches.

-- series = number of the first game played by the same two teams; a rematch keeps it.
ALTER TABLE custom_games ADD COLUMN IF NOT EXISTS format TEXT NOT NULL DEFAULT 'balanced';
ALTER TABLE custom_games ADD COLUMN IF NOT EXISTS series INT;
UPDATE custom_games SET series = number WHERE series IS NULL;

-- draft: the captains' picks so far, NULL when nobody is drafting. last_action: shown on the card.
ALTER TABLE customs ADD COLUMN IF NOT EXISTS draft JSONB;
ALTER TABLE customs ADD COLUMN IF NOT EXISTS last_action TEXT;

-- Who really played a decided game: a member replaced later in the evening keeps it for their achievements.
CREATE TABLE IF NOT EXISTS custom_played (
    custom_id  BIGINT NOT NULL REFERENCES customs (id) ON DELETE CASCADE,
    user_id    BIGINT NOT NULL,
    PRIMARY KEY (custom_id, user_id)
);

-- Members who said they can play none of the slots.
CREATE TABLE IF NOT EXISTS custom_unavailable (
    custom_id  BIGINT NOT NULL REFERENCES customs (id) ON DELETE CASCADE,
    user_id    BIGINT NOT NULL,
    said_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (custom_id, user_id)
);
