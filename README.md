# Cricket Analytics & Performance Prediction System

A Flask web application backed by PostgreSQL for managing cricket players and matches, viewing batting reports, and generating a transparent baseline performance estimate.

## Requirements
- Python 3.10+
- PostgreSQL 13+

## Setup (Windows)
1. Install Python and PostgreSQL.
2. Open pgAdmin or psql and create the database:
   ```sql
   CREATE DATABASE cricket_analytics;
   ```
3. Select the `cricket_analytics` database and run the contents of `schema.sql`.
4. Open Command Prompt in this project folder and create a virtual environment:
   ```bat
   python -m venv venv
   venv\Scripts\activate
   pip install -r requirements.txt
   ```
5. Copy `.env.example` to `.env` and enter your PostgreSQL port (5432 by default, some installs use 5433) and password. Set a new `SECRET_KEY` and admin password.
6. Run:
   ```bat
   python app.py
   ```
7. Open http://127.0.0.1:5000 and log in using `ADMIN_USER` and `ADMIN_PASSWORD` from `.env` (development defaults: `admin` / `admin123`).

## Features
- Admin login/logout with CSRF protection, safe post-login redirects, secure session-cookie settings, and show/hide password control
- Dashboard summary cards and top-player report
- Player CRUD (add, list/search, edit, delete)
- Dashboard: latest result, KPI cards, top run scorers and wicket takers (bar charts), team form, "how matches are won" donut, and tournament leaders
- Logout button in the top bar and sidebar
- Match scorecards: runs, wickets and overs for both teams, batting order, format (T10/T20/ODI), venue. The winner and margin ("won by 4 runs" / "won by 6 wickets" / tie) are calculated automatically
- Tournaments: create tournaments, attach matches to them (or leave as friendly), filter matches by tournament, and a points table per tournament (win = 2, tie = 1)
- Tournament squads: add teams and their players inside a tournament (existing players are reused), remove players or teams, and the points table also lists teams with 0 matches
- Edit and delete for batting and bowling records
- Match edit, delete and "No result" matches
- Stats page to add batting and bowling records. Pick an existing player or type a new one, and pick an existing match or create one with any two teams (strike rate calculated automatically)
- Reports: batting, bowling (every bowler listed, with economy) and team win/loss record
- Batting statistics report
- Performance estimate using expected runs and available historical average

## Upgrading an existing database
On startup the app runs `migration.sql` automatically (safe to run many times) to add the new scorecard columns. You can also run `migration.sql` manually in pgAdmin.

## Important notes
- The included sample figures are illustrative academic demo data, not verified live cricket statistics.
- The prediction page currently uses a transparent baseline calculation, not a trained machine-learning model. A real predictive model requires a larger historical dataset and validation.
- Change the demo credentials and generate a long random `SECRET_KEY` before any public deployment. Use HTTPS and set `COOKIE_SECURE=true` in production. The app includes CSRF protection for form submissions. Default credentials are for local development only.


## Playing XI and 15-player tournament squads
For an existing database, run `migration_playing_xi.sql` once in pgAdmin Query Tool.
When adding/editing a match, enter up to 11 names for each team's Playing XI. Tick
"Mark these as demo / fake Playing XI" when using sample names. Tournament squads
accept a maximum of 15 players per team; the interface shows the current squad count.
