"""Player profile, photo upload, compare, Best XI aur CSV export."""
import csv, io, os
from flask import Response, abort, flash, redirect, render_template, request, url_for

SQL = '''WITH bat AS (SELECT b.player_id, COUNT(*) inns, SUM(b.runs) runs, MAX(b.runs) highest,
      SUM(b.balls_faced) balls FROM batting_stats b LEFT JOIN matches m ON m.id=b.match_id
      WHERE (%s='' OR m.match_format=%s) GROUP BY b.player_id),
  bowl AS (SELECT w.player_id, SUM(w.wickets) wickets, SUM(w.runs_conceded) conceded,
      SUM(FLOOR(w.overs)*6+ROUND((w.overs-FLOOR(w.overs))*10)) bowled FROM bowling_stats w
      LEFT JOIN matches m ON m.id=w.match_id WHERE (%s='' OR m.match_format=%s) GROUP BY w.player_id),
  games AS (SELECT x.player_id, COUNT(DISTINCT x.match_id) matches FROM
      (SELECT player_id, match_id FROM batting_stats UNION SELECT player_id, match_id FROM bowling_stats) x
      LEFT JOIN matches m ON m.id=x.match_id WHERE (%s='' OR m.match_format=%s) GROUP BY x.player_id)
  SELECT p.id, p.name, p.country, p.role, COALESCE(g.matches,0) matches, COALESCE(bat.runs,0) runs,
    COALESCE(bat.highest,0) highest, ROUND(bat.runs*100.0/NULLIF(bat.balls,0),1) strike_rate,
    ROUND(bat.runs*1.0/NULLIF(bat.inns,0),1) runs_per_innings, COALESCE(bowl.wickets,0) wickets,
    ROUND(bowl.conceded*6.0/NULLIF(bowl.bowled,0),2) economy
  FROM players p LEFT JOIN bat ON bat.player_id=p.id LEFT JOIN bowl ON bowl.player_id=p.id
  LEFT JOIN games g ON g.player_id=p.id ORDER BY p.name'''


def register(app, query, login_required):
    def summary():
        fmt = request.args.get('format', '')
        return query(SQL, (fmt,) * 6), fmt

    def formats():
        return [r['match_format'] for r in query('SELECT DISTINCT match_format FROM matches ORDER BY 1')]

    @app.route('/players/<int:player_id>')
    @login_required
    def profile(player_id):
        rows, fmt = summary()
        player = next((r for r in rows if r['id'] == player_id), None) or abort(404)
        recent = query('''SELECT m.match_date, m.team_a, m.team_b, m.match_format, b.runs, b.balls_faced
            FROM batting_stats b JOIN matches m ON m.id=b.match_id
            WHERE b.player_id=%s AND (%s='' OR m.match_format=%s)
            ORDER BY m.match_date DESC, b.id DESC LIMIT 10''', (player_id, fmt, fmt))
        return render_template('profile.html', p=player, recent=recent, fmt=fmt, formats=formats())

    @app.route('/players/<int:player_id>/photo', methods=['POST'])
    @login_required
    def upload_photo(player_id):
        if not query('SELECT id FROM players WHERE id=%s', (player_id,), one=True):
            abort(404)
        f = request.files.get('photo')
        data = f.read(3 * 1024 * 1024 + 1) if f else b''
        if len(data) > 3 * 1024 * 1024 or not data.startswith((b'\x89PNG', b'\xff\xd8\xff')):
            flash('PNG ya JPG photo chunein, 3 MB tak.', 'error')
        else:
            folder = os.path.join(app.static_folder, 'players')
            os.makedirs(folder, exist_ok=True)
            with open(os.path.join(folder, f'{player_id}.png'), 'wb') as out:
                out.write(data)
            flash('Photo save ho gayi.', 'success')
        return redirect(url_for('profile', player_id=player_id))

    @app.route('/compare')
    @login_required
    def compare():
        rows, fmt = summary()
        by_id = {r['id']: r for r in rows}
        a, b = (by_id.get(request.args.get(k, type=int)) for k in ('a', 'b'))
        return render_template('compare.html', players=rows, a=a, b=b, fmt=fmt, formats=formats())

    @app.route('/best-xi', methods=['GET', 'POST'])
    @login_required
    def best_xi():
        query('CREATE TABLE IF NOT EXISTS best_xi_picks '
              '(player_id INTEGER PRIMARY KEY REFERENCES players(id) ON DELETE CASCADE)', commit=True)
        rows, fmt = summary()
        if request.method == 'POST':
            valid = {r['id'] for r in rows}
            ids = set(request.form.getlist('player', type=int)) & valid
            if request.form.get('action') == 'auto':
                ids = set()
            elif not ids or len(ids) > 11:
                flash('1 se 11 players tak chunein.', 'error')
                return redirect(url_for('best_xi', format=fmt))
            query('DELETE FROM best_xi_picks', commit=True)
            for i in ids:
                query('INSERT INTO best_xi_picks VALUES (%s)', (i,), commit=True)
            flash('Team save ho gayi.' if ids else 'Auto suggestion wapas aa gayi.', 'success')
            return redirect(url_for('best_xi', format=fmt))

        def score(r):
            return (r['runs'] + 20 * r['wickets']) / r['matches'] if r['matches'] else 0

        picked = {r['player_id'] for r in query('SELECT player_id FROM best_xi_picks')}
        if picked:
            team = [r for r in rows if r['id'] in picked]
        else:
            pool = sorted((r for r in rows if r['matches']), key=score, reverse=True)
            team = []
            for role, n in (('Wicketkeeper Batter', 1), ('Batter', 4), ('All-rounder', 2), ('Bowler', 4)):
                team += [r for r in pool if r['role'] == role][:n]
            team += [r for r in pool if r not in team][:11 - len(team)]
        return render_template('bestxi.html', team=[(r, round(score(r), 1)) for r in team], players=rows,
                               picked={r['id'] for r in team}, manual=bool(picked), fmt=fmt, formats=formats())

    @app.route('/export/players.csv')
    @login_required
    def export_players():
        rows, _ = summary()
        out = io.StringIO()
        keys = ['name', 'country', 'role', 'matches', 'runs', 'highest', 'strike_rate', 'wickets', 'economy']
        w = csv.writer(out)
        w.writerow(keys)
        for r in rows:
            values = [r[k] for k in keys]
            # spreadsheet formula injection se bachao
            w.writerow(["'" + v if isinstance(v, str) and v.startswith(('=', '+', '-', '@')) else v for v in values])
        return Response(out.getvalue(), mimetype='text/csv',
                        headers={'Content-Disposition': 'attachment; filename=players.csv'})
