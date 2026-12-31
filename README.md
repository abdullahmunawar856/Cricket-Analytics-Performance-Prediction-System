# Cricket Analytics & Performance Prediction System

A Flask and PostgreSQL web app for managing cricket players, matches and tournaments, and analysing player performance. It has a white "spatial UI" with floating glass-style panels.

## Features

- **Dashboard:** featured player banner, recent batting form chart, team roster, top run scorers and wicket takers, recent results, team form and tournaments
- **Players:** squad cards grouped by role, search, add, edit, delete and CSV download
- **Player profile:** batting and bowling figures, recent innings and photo upload (PNG/JPG, up to 3 MB); a default illustration is shown without a photo
- **Compare:** two players side by side
- **Best XI:** automatic suggestion from match records, or pick up to 11 players yourself
- **Format filter:** on player profile, Compare and Best XI
- **Matches:** T10/T20/ODI scorecards with automatic result and margin, and a Playing XI
- **Tournaments:** squads of up to 15 players per team and a points table
- **Stats and Reports:** batting and bowling records, strike rate, economy and team win/loss
- **Prediction:** a simple baseline estimate (not a machine-learning model)
- **Login:** single admin account with CSRF protection

## Tech stack

Python, Flask, PostgreSQL, Jinja templates, CSS and Chart.js (loaded from a CDN).

## Requirements

- Python 3.10+
- PostgreSQL 13+

## Setup (Windows)

1. Create the database in pgAdmin or psql:
   ```sql
   CREATE DATABASE cricket_analytics;
   ```
2. Open that database and run `schema.sql`.
3. In the project folder:
   ```bat
   python -m venv venv
   venv\Scripts\activate
   pip install -r requirements.txt
   ```
4. Create a file named `.env` in the project folder:
   ```ini
   SECRET_KEY=use-a-long-random-value
   DB_HOST=localhost
   DB_PORT=5432
   DB_NAME=cricket_analytics
   DB_USER=postgres
   DB_PASSWORD=your_postgres_password
   ADMIN_USER=admin
   ADMIN_PASSWORD=choose_your_own_password
   ```
   Some PostgreSQL installs use port `5433`. There is no default admin password.
5. Start the app:
   ```bat
   python app.py
   ```
6. Open http://127.0.0.1:5000 and sign in.

## Upgrading an existing database

- The app applies `migration.sql` on startup.
- Run `migration_playing_xi.sql` once in pgAdmin if the Playing XI table is missing.
- The `best_xi_picks` table is created when the Best XI page is first opened.

## Troubleshooting login

- Check that `.env` is saved and contains `ADMIN_PASSWORD`, then restart the app.
- Make sure only one copy of the app is running. Stop it with `Ctrl+C`.

## Notes

- Never commit `.env`.
- Sample figures are demo data, not official cricket statistics.
- This is set up for local use. Before putting it online, turn off debug mode, use a production server and HTTPS, and set `COOKIE_SECURE=true`.
