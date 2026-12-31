-- Safe to run many times. Upgrades an existing database to the new match-scoreboard + tournaments schema.
CREATE TABLE IF NOT EXISTS tournaments (
    id SERIAL PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    season VARCHAR(20),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX IF NOT EXISTS tournaments_name_season_uq ON tournaments (lower(name), COALESCE(lower(season), ''));

ALTER TABLE matches
    ADD COLUMN IF NOT EXISTS venue VARCHAR(100),
    ADD COLUMN IF NOT EXISTS match_format VARCHAR(10) NOT NULL DEFAULT 'T20',
    ADD COLUMN IF NOT EXISTS status VARCHAR(20) NOT NULL DEFAULT 'Completed',
    ADD COLUMN IF NOT EXISTS batting_first VARCHAR(60),
    ADD COLUMN IF NOT EXISTS team_a_runs INTEGER CHECK (team_a_runs >= 0),
    ADD COLUMN IF NOT EXISTS team_a_wickets INTEGER CHECK (team_a_wickets BETWEEN 0 AND 10),
    ADD COLUMN IF NOT EXISTS team_a_overs NUMERIC(4,1) CHECK (team_a_overs >= 0),
    ADD COLUMN IF NOT EXISTS team_b_runs INTEGER CHECK (team_b_runs >= 0),
    ADD COLUMN IF NOT EXISTS team_b_wickets INTEGER CHECK (team_b_wickets BETWEEN 0 AND 10),
    ADD COLUMN IF NOT EXISTS team_b_overs NUMERIC(4,1) CHECK (team_b_overs >= 0),
    ADD COLUMN IF NOT EXISTS winner VARCHAR(60),
    ADD COLUMN IF NOT EXISTS tournament_id INTEGER REFERENCES tournaments(id) ON DELETE SET NULL;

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

-- Give the 3 original demo matches proper scorecards (only if they are still untouched).
UPDATE matches SET batting_first='Pakistan', team_a_runs=176, team_a_wickets=6, team_a_overs=20.0,
    team_b_runs=172, team_b_wickets=8, team_b_overs=20.0, winner='Pakistan', result='Pakistan won by 4 runs'
WHERE team_a='Pakistan' AND team_b='India' AND match_date='2026-01-10' AND team_a_runs IS NULL AND result='Pakistan won';

UPDATE matches SET batting_first='England', team_a_runs=155, team_a_wickets=4, team_a_overs=17.2,
    team_b_runs=154, team_b_wickets=9, team_b_overs=20.0, winner='Australia', result='Australia won by 6 wickets'
WHERE team_a='Australia' AND team_b='England' AND match_date='2026-01-12' AND team_a_runs IS NULL AND result='Australia won';

UPDATE matches SET batting_first='Pakistan', team_a_runs=168, team_a_wickets=7, team_a_overs=20.0,
    team_b_runs=169, team_b_wickets=3, team_b_overs=18.4, winner='Australia', result='Australia won by 7 wickets'
WHERE team_a='Pakistan' AND team_b='Australia' AND match_date='2026-01-15' AND team_a_runs IS NULL AND result='Australia won';

-- One-time sample data: bowlers with bowling stats, two sample tournaments with teams and players.
-- (Illustrative figures. Runs once; after that you can edit or delete anything freely.)
DO $$
DECLARE t1 INTEGER; t2 INTEGER;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM app_meta WHERE key = 'demo_v2') THEN
    INSERT INTO players(name, country, role)
    SELECT v.name, v.country, v.role
    FROM (VALUES ('Shaheen Afridi','Pakistan','Bowler'), ('Jasprit Bumrah','India','Bowler'),
                 ('Pat Cummins','Australia','Bowler'), ('Jos Buttler','England','Wicketkeeper Batter'))
         AS v(name, country, role)
    WHERE NOT EXISTS (SELECT 1 FROM players p WHERE lower(p.name) = lower(v.name));

    IF NOT EXISTS (SELECT 1 FROM bowling_stats) THEN
      INSERT INTO bowling_stats(player_id, wickets, runs_conceded, overs)
      SELECT p.id, v.w, v.r, v.o
      FROM (VALUES ('Shaheen Afridi', 98, 1520, 205.0), ('Jasprit Bumrah', 89, 1290, 186.4),
                   ('Pat Cummins', 74, 1180, 150.0)) AS v(name, w, r, o)
      JOIN players p ON lower(p.name) = lower(v.name);
    END IF;

    INSERT INTO tournaments(name, season) VALUES ('Tri-Series', '2026') ON CONFLICT DO NOTHING;
    INSERT INTO tournaments(name, season) VALUES ('Champions Cup', '2026') ON CONFLICT DO NOTHING;
    SELECT id INTO t1 FROM tournaments WHERE lower(name) = 'tri-series' AND season = '2026';
    SELECT id INTO t2 FROM tournaments WHERE lower(name) = 'champions cup' AND season = '2026';

    INSERT INTO tournament_teams(tournament_id, name)
    SELECT t1, x FROM unnest(ARRAY['Pakistan','India','Australia']) AS x ON CONFLICT DO NOTHING;
    INSERT INTO tournament_teams(tournament_id, name)
    SELECT t2, x FROM unnest(ARRAY['Australia','England']) AS x ON CONFLICT DO NOTHING;

    INSERT INTO tournament_players(team_id, player_id)
    SELECT tt.id, p.id FROM tournament_teams tt
    JOIN players p ON lower(p.country) = lower(tt.name)
    WHERE tt.tournament_id IN (t1, t2) ON CONFLICT DO NOTHING;

    UPDATE matches SET tournament_id = t1
    WHERE tournament_id IS NULL AND (
        (team_a = 'Pakistan' AND team_b = 'India' AND match_date = '2026-01-10') OR
        (team_a = 'Pakistan' AND team_b = 'Australia' AND match_date = '2026-01-15'));
    UPDATE matches SET tournament_id = t2
    WHERE tournament_id IS NULL AND team_a = 'Australia' AND team_b = 'England' AND match_date = '2026-01-12';

    INSERT INTO matches(team_a, team_b, match_date, match_format, batting_first, team_a_runs, team_a_wickets,
        team_a_overs, team_b_runs, team_b_wickets, team_b_overs, winner, result, tournament_id)
    SELECT 'India', 'Australia', '2026-01-18', 'T20', 'India', 165, 7, 20.0, 166, 5, 19.2,
           'Australia', 'Australia won by 5 wickets', t1
    WHERE t1 IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM matches WHERE team_a = 'India' AND team_b = 'Australia' AND match_date = '2026-01-18');

    INSERT INTO app_meta(key) VALUES ('demo_v2');
  END IF;
END $$;
