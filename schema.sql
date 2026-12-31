-- Cricket Analytics & Performance Prediction System
-- Create database first: CREATE DATABASE cricket_analytics;

CREATE TABLE IF NOT EXISTS players (
    id SERIAL PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    country VARCHAR(60) NOT NULL,
    role VARCHAR(30) NOT NULL DEFAULT 'Batter',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS tournaments (
    id SERIAL PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    season VARCHAR(20),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX IF NOT EXISTS tournaments_name_season_uq ON tournaments (lower(name), COALESCE(lower(season), ''));

CREATE TABLE IF NOT EXISTS matches (
    id SERIAL PRIMARY KEY,
    team_a VARCHAR(60) NOT NULL,
    team_b VARCHAR(60) NOT NULL,
    result VARCHAR(120),
    match_date DATE DEFAULT CURRENT_DATE,
    venue VARCHAR(100),
    match_format VARCHAR(10) NOT NULL DEFAULT 'T20',
    status VARCHAR(20) NOT NULL DEFAULT 'Completed',
    batting_first VARCHAR(60),
    team_a_runs INTEGER CHECK (team_a_runs >= 0),
    team_a_wickets INTEGER CHECK (team_a_wickets BETWEEN 0 AND 10),
    team_a_overs NUMERIC(4,1) CHECK (team_a_overs >= 0),
    team_b_runs INTEGER CHECK (team_b_runs >= 0),
    team_b_wickets INTEGER CHECK (team_b_wickets BETWEEN 0 AND 10),
    team_b_overs NUMERIC(4,1) CHECK (team_b_overs >= 0),
    winner VARCHAR(60),
    tournament_id INTEGER REFERENCES tournaments(id) ON DELETE SET NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CHECK (team_a <> team_b)
);

CREATE TABLE IF NOT EXISTS batting_stats (
    id SERIAL PRIMARY KEY,
    player_id INTEGER NOT NULL REFERENCES players(id) ON DELETE CASCADE,
    match_id INTEGER REFERENCES matches(id) ON DELETE SET NULL,
    runs INTEGER NOT NULL DEFAULT 0 CHECK (runs >= 0),
    balls_faced INTEGER NOT NULL DEFAULT 0 CHECK (balls_faced >= 0),
    strike_rate NUMERIC(6,2) NOT NULL DEFAULT 0 CHECK (strike_rate >= 0),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS bowling_stats (
    id SERIAL PRIMARY KEY,
    player_id INTEGER NOT NULL REFERENCES players(id) ON DELETE CASCADE,
    match_id INTEGER REFERENCES matches(id) ON DELETE SET NULL,
    wickets INTEGER NOT NULL DEFAULT 0 CHECK (wickets >= 0),
    runs_conceded INTEGER NOT NULL DEFAULT 0 CHECK (runs_conceded >= 0),
    overs NUMERIC(4,1) NOT NULL DEFAULT 0 CHECK (overs >= 0),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

INSERT INTO players(name,country,role)
SELECT v.name,v.country,v.role FROM (VALUES
 ('Babar Azam','Pakistan','Batter'),
 ('Mohammad Rizwan','Pakistan','Wicketkeeper Batter'),
 ('Virat Kohli','India','Batter'),
 ('Travis Head','Australia','Batter')
) AS v(name,country,role)
WHERE NOT EXISTS (SELECT 1 FROM players);

INSERT INTO matches(team_a,team_b,match_date,match_format,batting_first,
    team_a_runs,team_a_wickets,team_a_overs,team_b_runs,team_b_wickets,team_b_overs,winner,result)
SELECT * FROM (VALUES
 ('Pakistan','India','2026-01-10'::date,'T20','Pakistan',176,6,20.0,172,8,20.0,'Pakistan','Pakistan won by 4 runs'),
 ('Australia','England','2026-01-12'::date,'T20','England',155,4,17.2,154,9,20.0,'Australia','Australia won by 6 wickets'),
 ('Pakistan','Australia','2026-01-15'::date,'T20','Pakistan',168,7,20.0,169,3,18.4,'Australia','Australia won by 7 wickets')
) AS v(team_a,team_b,match_date,match_format,batting_first,team_a_runs,team_a_wickets,team_a_overs,team_b_runs,team_b_wickets,team_b_overs,winner,result)
WHERE NOT EXISTS (SELECT 1 FROM matches);

INSERT INTO batting_stats(player_id,runs,balls_faced,strike_rate)
SELECT p.id,v.runs,v.balls,v.sr FROM (VALUES
 ('Babar Azam',1250,944,132.4),
 ('Mohammad Rizwan',980,763,128.5),
 ('Virat Kohli',1420,1027,138.2),
 ('Travis Head',1100,709,155.1)
) AS v(name,runs,balls,sr)
JOIN players p ON p.name=v.name
WHERE NOT EXISTS (SELECT 1 FROM batting_stats);

CREATE TABLE IF NOT EXISTS app_meta (key VARCHAR(50) PRIMARY KEY);

CREATE TABLE IF NOT EXISTS tournament_teams (
    id SERIAL PRIMARY KEY,
    tournament_id INTEGER NOT NULL REFERENCES tournaments(id) ON DELETE CASCADE,
    name VARCHAR(60) NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS tournament_teams_uq ON tournament_teams (tournament_id, lower(name));

CREATE TABLE IF NOT EXISTS tournament_players (
    id SERIAL PRIMARY KEY,
    team_id INTEGER NOT NULL REFERENCES tournament_teams(id) ON DELETE CASCADE,
    player_id INTEGER NOT NULL REFERENCES players(id) ON DELETE CASCADE,
    UNIQUE (team_id, player_id)
);


-- Playing XI for every match (supports real and demo/fake line-ups).
CREATE TABLE IF NOT EXISTS match_playing_xi (
    id SERIAL PRIMARY KEY,
    match_id INTEGER NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
    team_name VARCHAR(60) NOT NULL,
    player_name VARCHAR(100) NOT NULL,
    is_fake BOOLEAN NOT NULL DEFAULT FALSE,
    UNIQUE(match_id, team_name, player_name)
);
