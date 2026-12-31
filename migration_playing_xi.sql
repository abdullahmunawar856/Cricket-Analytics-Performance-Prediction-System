CREATE TABLE IF NOT EXISTS match_playing_xi (
    id SERIAL PRIMARY KEY,
    match_id INTEGER NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
    team_name VARCHAR(60) NOT NULL,
    player_name VARCHAR(100) NOT NULL,
    is_fake BOOLEAN NOT NULL DEFAULT FALSE,
    UNIQUE(match_id, team_name, player_name)
);
