import os
import re
from datetime import date as _date, datetime
from decimal import Decimal, InvalidOperation
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, flash, session
from flask_wtf.csrf import CSRFProtect
from urllib.parse import urlparse
import psycopg2
from psycopg2.extras import RealDictCursor
from dotenv import load_dotenv
load_dotenv(override=True)

app = Flask(__name__)
app.secret_key = os.getenv('SECRET_KEY', 'change-this-secret-key')
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE='Lax',
    SESSION_COOKIE_SECURE=os.getenv('COOKIE_SECURE', 'false').lower() == 'true',
    PERMANENT_SESSION_LIFETIME=__import__('datetime').timedelta(hours=8),
)
csrf = CSRFProtect(app)


def safe_local_url(target):
    """Only allow same-site relative redirect targets after login."""
    if not target:
        return None
    parsed = urlparse(target)
    if parsed.scheme or parsed.netloc or not target.startswith('/') or target.startswith('//'):
        return None
    return target



def env(*names, default=None):
    """Return the first non-empty environment variable (supports DB_* and PG* names)."""
    for name in names:
        value = os.getenv(name)
        if value not in (None, ''):
            return value
    return default


DB_CONFIG = {
    'host': env('DB_HOST', 'PGHOST', default='localhost'),
    'port': env('DB_PORT', 'PGPORT', default='5433'),
    'dbname': env('DB_NAME', 'PGDATABASE', default='cricket_analytics'),
    'user': env('DB_USER', 'PGUSER', default='postgres'),
    'password': env('DB_PASSWORD', 'PGPASSWORD', default='postgres'),
}

FORMATS = {'T10': 10, 'T20': 20, 'ODI': 50}


def get_db():
    return psycopg2.connect(**DB_CONFIG, cursor_factory=RealDictCursor)


def query(sql, params=(), one=False, commit=False):
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            result = cur.fetchone() if one else cur.fetchall() if cur.description else None
        if commit:
            conn.commit()
        return result
    finally:
        conn.close()


def ensure_schema():
    """Upgrade an existing database to the scoreboard schema (idempotent)."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'migration.sql')
    try:
        with open(path, encoding='utf-8') as fh:
            sql = fh.read()
        conn = get_db()
        try:
            with conn.cursor() as cur:
                cur.execute(sql)
            conn.commit()
        finally:
            conn.close()
    except Exception as exc:  # keep the app importable even if the DB is down
        print(f'[warning] Could not apply migration.sql: {exc}')


MATCH_SELECT = '''SELECT m.*, t.name AS tournament_name, t.season AS tournament_season
    FROM matches m LEFT JOIN tournaments t ON t.id = m.tournament_id'''


def fmt_overs(value):
    if value is None:
        return ''
    d = Decimal(value)
    return str(int(d)) if d == int(d) else str(d)


def decorate(m):
    """Add display helpers (scores, winner flags) to a match row."""
    for side in ('a', 'b'):
        runs = m.get(f'team_{side}_runs')
        if runs is None:
            m[f'{side}_score'] = None
            m[f'{side}_ov'] = ''
        else:
            m[f'{side}_score'] = f"{runs}/{m[f'team_{side}_wickets']}"
            m[f'{side}_ov'] = fmt_overs(m[f'team_{side}_overs'])
    if m.get('tournament_name'):
        m['tournament'] = m['tournament_name'] + (f" {m['tournament_season']}" if m.get('tournament_season') else '')
    else:
        m['tournament'] = None
    m['a_win'] = bool(m.get('winner')) and m['winner'] == m['team_a']
    m['b_win'] = bool(m.get('winner')) and m['winner'] == m['team_b']
    return m


def to_int(value, label, lo=0, hi=None):
    if value is None or str(value).strip() == '':
        raise ValueError(f'{label} is required.')
    try:
        number = int(str(value).strip())
    except ValueError:
        raise ValueError(f'{label} must be a whole number.')
    if number < lo or (hi is not None and number > hi):
        raise ValueError(f'{label} must be between {lo} and {hi}.' if hi is not None else f'{label} must be {lo} or more.')
    return number


def parse_overs(value, label, max_overs):
    """Cricket overs: 17.4 means 17 overs and 4 balls (balls part can only be 0-5)."""
    if value is None or str(value).strip() == '':
        raise ValueError(f'{label} is required.')
    try:
        d = Decimal(str(value).strip())
    except InvalidOperation:
        raise ValueError(f'{label} must be a number like 20 or 17.4.')
    if d != d.quantize(Decimal('0.1')) or d < 0:
        raise ValueError(f'{label} must look like 20 or 17.4.')
    if int(d * 10) % 10 > 5:
        raise ValueError(f'{label}: balls part must be 0-5 (e.g. 17.5 is valid, 17.6 is not).')
    if d > max_overs:
        raise ValueError(f'{label} cannot be more than {max_overs} overs in this format.')
    return d


def plural(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def compute_result(team_a, team_b, batting_first, a_runs, a_wkts, b_runs, b_wkts):
    """Return (winner, result_text). batting_first is 'A' or 'B'."""
    if a_runs == b_runs:
        return None, 'Match tied'
    a_wins = a_runs > b_runs
    winner = team_a if a_wins else team_b
    winner_batted_first = (a_wins == (batting_first == 'A'))
    if winner_batted_first:
        return winner, f"{winner} won by {plural(abs(a_runs - b_runs), 'run')}"
    chaser_wkts = a_wkts if a_wins else b_wkts
    if chaser_wkts >= 10:
        raise ValueError('The chasing team cannot win if it is all out (10 wickets lost). Check the batting order and wickets.')
    return winner, f"{winner} won by {plural(10 - chaser_wkts, 'wicket')}"


def parse_match(form):
    errors = []
    team_a = form.get('team_a', '').strip()
    team_b = form.get('team_b', '').strip()
    fmt = form.get('match_format', 'T20')
    fmt = fmt if fmt in FORMATS else 'T20'
    status = 'No result' if form.get('status') == 'no_result' else 'Completed'
    first = form.get('batting_first', 'A')
    first = first if first in ('A', 'B') else 'A'
    venue = form.get('venue', '').strip()[:100] or None
    date_text = form.get('match_date') or _date.today().isoformat()
    try:
        datetime.strptime(date_text, '%Y-%m-%d')
    except ValueError:
        errors.append('Enter a valid match date.')
    if not team_a or not team_b:
        errors.append('Enter both team names.')
    elif team_a.lower() == team_b.lower():
        errors.append('Team A and Team B must be different.')

    data = dict(team_a=team_a, team_b=team_b, match_date=date_text, venue=venue, match_format=fmt, status=status,
                batting_first=None, team_a_runs=None, team_a_wickets=None, team_a_overs=None,
                team_b_runs=None, team_b_wickets=None, team_b_overs=None, winner=None, result='No result')
    if status == 'Completed' and not errors:
        try:
            limit = FORMATS[fmt]
            a_runs = to_int(form.get('a_runs'), f'{team_a} runs', 0, 2000)
            a_wkts = to_int(form.get('a_wkts'), f'{team_a} wickets', 0, 10)
            a_ov = parse_overs(form.get('a_ov'), f'{team_a} overs', limit)
            b_runs = to_int(form.get('b_runs'), f'{team_b} runs', 0, 2000)
            b_wkts = to_int(form.get('b_wkts'), f'{team_b} wickets', 0, 10)
            b_ov = parse_overs(form.get('b_ov'), f'{team_b} overs', limit)
            winner, text = compute_result(team_a, team_b, first, a_runs, a_wkts, b_runs, b_wkts)
            data.update(batting_first=team_a if first == 'A' else team_b, team_a_runs=a_runs, team_a_wickets=a_wkts,
                        team_a_overs=a_ov, team_b_runs=b_runs, team_b_wickets=b_wkts, team_b_overs=b_ov,
                        winner=winner, result=text)
        except ValueError as exc:
            errors.append(str(exc))
    return data, errors


def match_form_values(m):
    """Turn a DB row into the flat dict the match form template expects."""
    return {
        'team_a': m['team_a'], 'team_b': m['team_b'], 'match_date': m['match_date'], 'venue': m['venue'] or '',
        'match_format': m['match_format'], 'status': 'no_result' if m['status'] == 'No result' else 'completed',
        'batting_first': 'B' if m['batting_first'] == m['team_b'] else 'A', 'tournament_id': m.get('tournament_id'),
        'a_runs': m['team_a_runs'], 'a_wkts': m['team_a_wickets'], 'a_ov': fmt_overs(m['team_a_overs']),
        'b_runs': m['team_b_runs'], 'b_wkts': m['team_b_wickets'], 'b_ov': fmt_overs(m['team_b_overs']),
    }


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get('admin'):
            return redirect(url_for('login'))
        return view(*args, **kwargs)
    return wrapped


@app.route('/login', methods=['GET', 'POST'])
def login():
    if session.get('admin'):
        return redirect(url_for('dashboard'))
    next_url = safe_local_url(request.args.get('next') or request.form.get('next'))
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        # Credentials are configured in .env; replace demo defaults before deployment.
        if username == os.getenv('ADMIN_USER', 'admin') and os.getenv('ADMIN_PASSWORD') and password == os.getenv('ADMIN_PASSWORD'):
            session.clear()
            session['admin'] = True
            session.permanent = True
            flash('Welcome back. You are now signed in.', 'success')
            return redirect(next_url or url_for('dashboard'))
        flash('Incorrect username or password. Please try again.', 'error')
    return render_template('login.html', next_url=next_url)


@app.route('/logout', methods=['GET', 'POST'])
def logout():
    session.clear()
    flash('You have been signed out.', 'success')
    return redirect(url_for('login'))


def with_pct(rows, key):
    top = max([float(r[key] or 0) for r in rows] or [0]) or 1
    for r in rows:
        r['pct'] = max(4, round(100 * float(r[key] or 0) / top)) if float(r[key] or 0) > 0 else 0
    return rows


def greeting():
    hour = datetime.now().hour
    return 'Good morning' if hour < 12 else 'Good afternoon' if hour < 18 else 'Good evening'


@app.route('/')
@login_required
def dashboard():
    stats = query('''SELECT
        (SELECT COUNT(*) FROM players) AS players,
        (SELECT COUNT(*) FROM matches) AS matches,
        (SELECT COUNT(*) FROM tournaments) AS tournaments,
        COALESCE((SELECT SUM(runs) FROM batting_stats), 0) AS runs,
        COALESCE((SELECT SUM(wickets) FROM bowling_stats), 0) AS wickets,
        COALESCE((SELECT ROUND(AVG(strike_rate)::numeric, 1) FROM batting_stats), 0) AS strike_rate''', one=True)
    top_batters = with_pct(query('''SELECT p.id, p.name, p.country, SUM(b.runs) AS runs,
        ROUND(AVG(b.strike_rate)::numeric, 1) AS strike_rate
        FROM players p JOIN batting_stats b ON b.player_id=p.id
        GROUP BY p.id HAVING SUM(b.runs) > 0 ORDER BY runs DESC, p.name LIMIT 5'''), 'runs')
    top_bowlers = with_pct(query('''SELECT p.id, p.name, p.country, SUM(w.wickets) AS wickets,
        ROUND(SUM(w.runs_conceded) * 6.0 / NULLIF(SUM(FLOOR(w.overs)*6 + ROUND((w.overs-FLOOR(w.overs))*10)), 0), 2) AS economy
        FROM players p JOIN bowling_stats w ON w.player_id=p.id
        GROUP BY p.id HAVING SUM(w.wickets) > 0 ORDER BY wickets DESC, p.name LIMIT 5'''), 'wickets')
    recent_matches = [decorate(m) for m in query(MATCH_SELECT + ' ORDER BY m.match_date DESC, m.id DESC LIMIT 5')]
    latest = next((m for m in recent_matches if m['a_score']), None)
    team_form = query('''WITH t AS (
            SELECT team_a AS team, winner FROM matches WHERE status='Completed' AND team_a_runs IS NOT NULL
            UNION ALL
            SELECT team_b, winner FROM matches WHERE status='Completed' AND team_a_runs IS NOT NULL)
        SELECT team, COUNT(*) AS played,
            COUNT(*) FILTER (WHERE winner = team) AS won,
            COUNT(*) FILTER (WHERE winner IS NOT NULL AND winner <> team) AS lost
        FROM t GROUP BY team ORDER BY won DESC, played DESC, team LIMIT 6''')
    for r in team_form:
        r['win_pct'] = round(100 * r['won'] / r['played']) if r['played'] else 0
    split = query('''SELECT COUNT(*) FILTER (WHERE winner IS NOT NULL AND winner = batting_first) AS defended,
            COUNT(*) FILTER (WHERE winner IS NOT NULL AND winner <> batting_first) AS chased,
            COUNT(*) FILTER (WHERE winner IS NULL) AS tied
        FROM matches WHERE status='Completed' AND team_a_runs IS NOT NULL''', one=True)
    total = split['defended'] + split['chased'] + split['tied']
    if total:
        d_pct = round(split['defended'] * 100 / total, 1)
        c_pct = round(split['chased'] * 100 / total, 1)
        split.update(total=total, d_pct=d_pct, c_end=round(d_pct + c_pct, 1))
    else:
        split['total'] = 0
    tournaments_list = query('''SELECT t.*,
        (SELECT COUNT(*) FROM matches m WHERE m.tournament_id=t.id) AS matches,
        (SELECT COUNT(*) FROM tournament_teams x WHERE x.tournament_id=t.id) AS teams
        FROM tournaments t ORDER BY t.created_at DESC, t.id DESC LIMIT 4''')
    for t in tournaments_list:
        table = query(STANDINGS_SQL, (t['id'], t['id'], t['id']))
        t['leader'] = table[0] if table and table[0]['played'] else None
    roster = query('SELECT id, name, role, country FROM players ORDER BY name')
    pid = request.args.get('player', type=int) or (top_batters[0]['id'] if top_batters else (roster[0]['id'] if roster else None))
    featured, form = None, []
    if pid:
        featured = query('''SELECT p.*,
            (SELECT COUNT(DISTINCT match_id) FROM (SELECT match_id FROM batting_stats WHERE player_id=p.id
                UNION SELECT match_id FROM bowling_stats WHERE player_id=p.id) x) AS matches,
            (SELECT COALESCE(SUM(runs),0) FROM batting_stats WHERE player_id=p.id) AS runs,
            (SELECT COALESCE(MAX(runs),0) FROM batting_stats WHERE player_id=p.id) AS highest,
            (SELECT ROUND(SUM(runs)*100.0/NULLIF(SUM(balls_faced),0),1) FROM batting_stats WHERE player_id=p.id) AS sr,
            (SELECT COALESCE(SUM(wickets),0) FROM bowling_stats WHERE player_id=p.id) AS wickets
            FROM players p WHERE p.id=%s''', (pid,), one=True)
        form = query('''SELECT b.runs, m.match_date FROM batting_stats b LEFT JOIN matches m ON m.id=b.match_id
            WHERE b.player_id=%s ORDER BY m.match_date DESC NULLS LAST, b.id DESC LIMIT 10''', (pid,))[::-1]
    return render_template('dashboard.html', roster=roster, featured=featured,
                           chart_labels=[str(r['match_date'] or 'No date') for r in form],
                           chart_runs=[r['runs'] for r in form], stats=stats, top_batters=top_batters, top_bowlers=top_bowlers,
                           recent_matches=recent_matches, latest=latest, team_form=team_form, split=split,
                           tournaments=tournaments_list, greeting=greeting())


@app.route('/players')
@login_required
def players():
    search = request.args.get('q', '').strip()
    rows = query('''SELECT p.*, COALESCE(SUM(b.runs),0) AS total_runs
        FROM players p LEFT JOIN batting_stats b ON b.player_id=p.id
        WHERE (%s = '' OR p.name ILIKE %s OR p.country ILIKE %s)
        GROUP BY p.id ORDER BY p.name''', (search, f'%{search}%', f'%{search}%'))
    return render_template('players.html', players=rows, search=search)


@app.route('/players/add', methods=['GET', 'POST'])
@app.route('/players/<int:player_id>/edit', methods=['GET', 'POST'])
@login_required
def player_form(player_id=None):
    player = query('SELECT * FROM players WHERE id=%s', (player_id,), one=True) if player_id else None
    if player_id and not player:
        flash('Player not found.', 'error')
        return redirect(url_for('players'))
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        country = request.form.get('country', '').strip()
        role = request.form.get('role', 'Batter').strip()
        if not name or not country:
            flash('Player name and country are required.', 'error')
        else:
            if player_id:
                query('UPDATE players SET name=%s,country=%s,role=%s WHERE id=%s', (name,country,role,player_id), commit=True)
                flash('Player updated successfully.', 'success')
            else:
                query('INSERT INTO players(name,country,role) VALUES(%s,%s,%s)', (name,country,role), commit=True)
                flash('Player added successfully.', 'success')
            return redirect(url_for('players'))
    return render_template('player_form.html', player=player)


@app.route('/players/<int:player_id>/delete', methods=['POST'])
@login_required
def delete_player(player_id):
    query('DELETE FROM players WHERE id=%s', (player_id,), commit=True)
    flash('Player deleted.', 'success')
    return redirect(url_for('players'))


@app.route('/matches')
@login_required
def matches():
    tid = request.args.get('tournament', '').strip()
    if tid.isdigit():
        rows = query(MATCH_SELECT + ' WHERE m.tournament_id=%s ORDER BY m.match_date DESC, m.id DESC', (int(tid),))
    elif tid == 'none':
        rows = query(MATCH_SELECT + ' WHERE m.tournament_id IS NULL ORDER BY m.match_date DESC, m.id DESC')
    else:
        rows = query(MATCH_SELECT + ' ORDER BY m.match_date DESC, m.id DESC')
    rows = [decorate(m) for m in rows]
    for m in rows:
        m['xi'] = query('SELECT team_name, player_name, is_fake FROM match_playing_xi WHERE match_id=%s ORDER BY id', (m['id'],))
    return render_template('matches.html', matches=rows, tournaments=query('SELECT * FROM tournaments ORDER BY name'), selected=tid)


MATCH_INSERT = '''INSERT INTO matches(team_a,team_b,match_date,venue,match_format,status,batting_first,tournament_id,
    team_a_runs,team_a_wickets,team_a_overs,team_b_runs,team_b_wickets,team_b_overs,winner,result)
    VALUES(%(team_a)s,%(team_b)s,%(match_date)s,%(venue)s,%(match_format)s,%(status)s,%(batting_first)s,%(tournament_id)s,
    %(team_a_runs)s,%(team_a_wickets)s,%(team_a_overs)s,%(team_b_runs)s,%(team_b_wickets)s,%(team_b_overs)s,%(winner)s,%(result)s)'''

MATCH_UPDATE = '''UPDATE matches SET team_a=%(team_a)s,team_b=%(team_b)s,match_date=%(match_date)s,venue=%(venue)s,
    match_format=%(match_format)s,status=%(status)s,batting_first=%(batting_first)s,tournament_id=%(tournament_id)s,
    team_a_runs=%(team_a_runs)s,team_a_wickets=%(team_a_wickets)s,team_a_overs=%(team_a_overs)s,
    team_b_runs=%(team_b_runs)s,team_b_wickets=%(team_b_wickets)s,team_b_overs=%(team_b_overs)s,
    winner=%(winner)s,result=%(result)s WHERE id=%(id)s'''


def save_match_xi(match_id, team_a, team_b, form):
    query('DELETE FROM match_playing_xi WHERE match_id=%s', (match_id,), commit=True)
    fake = form.get('xi_fake') == 'yes'
    for team, field in ((team_a, 'xi_a'), (team_b, 'xi_b')):
        names = [x.strip()[:100] for x in form.get(field, '').replace(',', '\\n').splitlines() if x.strip()]
        for name in names[:11]:
            query('''INSERT INTO match_playing_xi(match_id,team_name,player_name,is_fake)
                     VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING''',
                  (match_id, team, name, fake), commit=True)


@app.route('/matches/add', methods=['GET', 'POST'])
@app.route('/matches/<int:match_id>/edit', methods=['GET', 'POST'])
@login_required
def match_form(match_id=None):
    match = query('SELECT * FROM matches WHERE id=%s', (match_id,), one=True) if match_id else None
    if match_id and not match:
        flash('Match not found.', 'error')
        return redirect(url_for('matches'))
    values = match_form_values(match) if match else {'status': 'completed', 'batting_first': 'A', 'match_format': 'T20'}
    if request.method == 'POST':
        data, errors = parse_match(request.form)
        if not errors:
            try:
                data['tournament_id'] = resolve_tournament(request.form)
            except (TypeError, ValueError) as exc:
                errors.append(friendly(exc, 'Please check the tournament.'))
        if errors:
            for err in errors:
                flash(err, 'error')
            values = request.form
        else:
            data['id'] = match_id
            if match_id:
                query(MATCH_UPDATE, data, commit=True)
                saved_id = match_id
            else:
                saved_id = query(MATCH_INSERT + ' RETURNING id', data, one=True, commit=True)['id']
            save_match_xi(saved_id, data['team_a'], data['team_b'], request.form)
            flash('Match updated successfully.' if match_id else 'Match added successfully.', 'success')
            return redirect(url_for('matches'))
    xi_a, xi_b = [], []
    if match:
        xi_rows = query('SELECT team_name, player_name FROM match_playing_xi WHERE match_id=%s ORDER BY id', (match_id,))
        xi_a = [r['player_name'] for r in xi_rows if r['team_name'] == match['team_a']]
        xi_b = [r['player_name'] for r in xi_rows if r['team_name'] == match['team_b']]
    return render_template('match_form.html', f=values, match=match, formats=FORMATS, tournaments=query('SELECT * FROM tournaments ORDER BY name'), team_names=team_names(), xi_a='\\n'.join(xi_a), xi_b='\\n'.join(xi_b))


@app.route('/matches/<int:match_id>/delete', methods=['POST'])
@login_required
def delete_match(match_id):
    query('DELETE FROM matches WHERE id=%s', (match_id,), commit=True)
    flash('Match deleted.', 'success')
    return redirect(url_for('matches'))


@app.route('/prediction', methods=['GET', 'POST'])
@login_required
def prediction():
    player_list = query('SELECT id,name,country FROM players ORDER BY name')
    result = None
    if request.method == 'POST':
        try:
            player_id = int(request.form.get('player_id'))
            expected = max(0, min(300, int(request.form.get('expected_runs', '0'))))
            player = query('SELECT * FROM players WHERE id=%s', (player_id,), one=True)
            if player:
                history = query('SELECT COALESCE(AVG(runs),0) AS avg_runs, COALESCE(AVG(strike_rate),0) AS avg_sr FROM batting_stats WHERE player_id=%s AND runs <= 300', (player_id,), one=True)  # ignore career-total rows; one innings can't exceed 300
                # Transparent baseline estimate, not a trained ML model.
                historical_avg = float(history['avg_runs'])
                estimate = round((expected * 0.6) + (historical_avg * 0.4)) if historical_avg else expected
                estimate = max(0, min(300, estimate))
                result = {'player': player['name'], 'estimate': estimate, 'low': max(0, estimate-7), 'high': min(300, estimate+7), 'historical_avg': round(historical_avg,1), 'method': 'Baseline estimate using entered expected runs and available historical average.'}
        except (TypeError, ValueError):
            flash('Please enter valid prediction values.', 'error')
    return render_template('prediction.html', players=player_list, result=result)


STANDINGS_SQL = '''WITH t AS (
        SELECT team_a AS team, winner FROM matches WHERE tournament_id=%s AND status='Completed' AND team_a_runs IS NOT NULL
        UNION ALL
        SELECT team_b, winner FROM matches WHERE tournament_id=%s AND status='Completed' AND team_a_runs IS NOT NULL),
    names AS (SELECT name AS team FROM tournament_teams WHERE tournament_id=%s
              UNION SELECT team FROM t),
    s AS (SELECT n.team, COUNT(t.team) AS played,
        COUNT(*) FILTER (WHERE lower(t.winner) = lower(n.team)) AS won,
        COUNT(*) FILTER (WHERE t.team IS NOT NULL AND t.winner IS NOT NULL AND lower(t.winner) <> lower(n.team)) AS lost,
        COUNT(*) FILTER (WHERE t.team IS NOT NULL AND t.winner IS NULL) AS tied
        FROM names n LEFT JOIN t ON lower(t.team) = lower(n.team) GROUP BY n.team)
    SELECT *, won*2 + tied AS points FROM s ORDER BY points DESC, won DESC, team'''


def get_or_create_player(name, team, role='Batter'):
    """Reuse a player with this name (same team first, else the only one with that name); otherwise create."""
    same = query('SELECT id FROM players WHERE lower(name)=lower(%s) AND lower(country)=lower(%s)', (name, team), one=True)
    if same:
        return same['id']
    others = query('SELECT id FROM players WHERE lower(name)=lower(%s)', (name,))
    if len(others) == 1:
        return others[0]['id']
    role = role if role in ROLES else 'Batter'
    return query('INSERT INTO players(name,country,role) VALUES(%s,%s,%s) RETURNING id', (name, team, role),
                 one=True, commit=True)['id']


def split_names(text):
    return [n.strip()[:100] for n in re.split(r'[,\n;]+', text or '') if n.strip()]


def add_players_to_team(tournament_id, team_id, team_name, names, role='Batter'):
    added, skipped = 0, []
    current = query('SELECT COUNT(*) AS n FROM tournament_players WHERE team_id=%s', (team_id,), one=True)['n']
    for name in names:
        if current >= 15:
            skipped.append(f"{name} (squad limit is 15 players)")
            continue
        pid = get_or_create_player(name, team_name, role)
        taken = query('''SELECT tt.name FROM tournament_players tp JOIN tournament_teams tt ON tt.id=tp.team_id
                       WHERE tt.tournament_id=%s AND tp.player_id=%s''', (tournament_id, pid), one=True)
        if taken:
            skipped.append(f"{name} (already in {taken['name']})")
            continue
        query('INSERT INTO tournament_players(team_id,player_id) VALUES(%s,%s) ON CONFLICT DO NOTHING', (team_id, pid), commit=True)
        added += 1
        current += 1
    return added, skipped


def add_team(tournament_id, team_name, names, role='Batter'):
    team_name = (team_name or '').strip()[:60]
    if not team_name:
        raise ValueError('Enter the team name.')
    team = query('SELECT id, name FROM tournament_teams WHERE tournament_id=%s AND lower(name)=lower(%s)',
                 (tournament_id, team_name), one=True)
    if not team:
        team = query('INSERT INTO tournament_teams(tournament_id,name) VALUES(%s,%s) RETURNING id, name',
                     (tournament_id, team_name), one=True, commit=True)
    return team, add_players_to_team(tournament_id, team['id'], team['name'], names, role)


def team_names():
    return [r['name'] for r in query('''SELECT name FROM (SELECT name FROM tournament_teams UNION
        SELECT team_a FROM matches UNION SELECT team_b FROM matches) x ORDER BY name''')]


@app.route('/tournaments')
@login_required
def tournaments():
    rows = query('''SELECT t.*, COUNT(m.id) AS matches,
        COUNT(m.id) FILTER (WHERE m.team_a_runs IS NOT NULL) AS played,
        (SELECT COUNT(*) FROM tournament_teams x WHERE x.tournament_id=t.id) AS teams,
        (SELECT COUNT(*) FROM tournament_players tp JOIN tournament_teams x ON x.id=tp.team_id
           WHERE x.tournament_id=t.id) AS players
        FROM tournaments t LEFT JOIN matches m ON m.tournament_id=t.id
        GROUP BY t.id ORDER BY t.created_at DESC, t.id DESC''')
    return render_template('tournaments.html', tournaments=rows)


@app.route('/tournaments/add', methods=['GET', 'POST'])
@app.route('/tournaments/<int:tournament_id>/edit', methods=['GET', 'POST'])
@login_required
def tournament_form(tournament_id=None):
    tournament = query('SELECT * FROM tournaments WHERE id=%s', (tournament_id,), one=True) if tournament_id else None
    if tournament_id and not tournament:
        flash('Tournament not found.', 'error')
        return redirect(url_for('tournaments'))
    if request.method == 'POST':
        name = request.form.get('name', '').strip()[:100]
        season = request.form.get('season', '').strip()[:20]
        if not name:
            flash('Tournament name is required.', 'error')
        elif query("SELECT 1 AS ok FROM tournaments WHERE lower(name)=lower(%s) AND COALESCE(lower(season),'')=lower(%s) AND id <> %s",
                   (name, season, tournament_id or 0), one=True):
            flash('A tournament with this name and season already exists.', 'error')
        else:
            if tournament_id:
                query('UPDATE tournaments SET name=%s, season=%s WHERE id=%s', (name, season or None, tournament_id), commit=True)
                flash('Tournament updated.', 'success')
            else:
                new_id = query('INSERT INTO tournaments(name,season) VALUES(%s,%s) RETURNING id', (name, season or None),
                               one=True, commit=True)['id']
                flash('Tournament added.', 'success')
                for line in request.form.get('teams', '').splitlines():
                    team, _, players_text = line.partition(':')
                    if team.strip():
                        add_team(new_id, team, split_names(players_text))
                return redirect(url_for('tournament_detail', tournament_id=new_id))
            return redirect(url_for('tournaments'))
        tournament = {'name': name, 'season': season}
    return render_template('tournament_form.html', tournament=tournament, editing=bool(tournament_id))


@app.route('/tournaments/<int:tournament_id>')
@login_required
def tournament_detail(tournament_id):
    tournament = query('SELECT * FROM tournaments WHERE id=%s', (tournament_id,), one=True)
    if not tournament:
        flash('Tournament not found.', 'error')
        return redirect(url_for('tournaments'))
    standings = query(STANDINGS_SQL, (tournament_id, tournament_id, tournament_id))
    rows = [decorate(m) for m in query(MATCH_SELECT + ' WHERE m.tournament_id=%s ORDER BY m.match_date DESC, m.id DESC', (tournament_id,))]
    for m in rows:
        m['xi'] = query('SELECT team_name, player_name, is_fake FROM match_playing_xi WHERE match_id=%s ORDER BY id', (m['id'],))
    teams_list = query('SELECT * FROM tournament_teams WHERE tournament_id=%s ORDER BY name', (tournament_id,))
    roster = query('''SELECT tp.id, tp.team_id, p.name, p.role FROM tournament_players tp
        JOIN players p ON p.id=tp.player_id JOIN tournament_teams tt ON tt.id=tp.team_id
        WHERE tt.tournament_id=%s ORDER BY p.name''', (tournament_id,))
    for t in teams_list:
        t['players'] = [r for r in roster if r['team_id'] == t['id']]
    return render_template('tournament_detail.html', tournament=tournament, standings=standings, matches=rows,
                           teams=teams_list, all_players=query('SELECT name, country FROM players ORDER BY name'), roles=ROLES)


def flash_added(added, skipped):
    if added:
        flash(f"{added} player{'' if added == 1 else 's'} added.", 'success')
    if skipped:
        flash('Skipped: ' + ', '.join(skipped), 'error')


@app.route('/tournaments/<int:tournament_id>/teams/add', methods=['POST'])
@login_required
def add_tournament_team(tournament_id):
    try:
        team, (added, skipped) = add_team(tournament_id, request.form.get('team_name'),
                                          split_names(request.form.get('players')), request.form.get('role', 'Batter'))
        flash(f"Team {team['name']} saved.", 'success')
        flash_added(added, skipped)
    except ValueError as exc:
        flash(str(exc), 'error')
    return redirect(url_for('tournament_detail', tournament_id=tournament_id))


@app.route('/tournaments/<int:tournament_id>/teams/<int:team_id>/players/add', methods=['POST'])
@login_required
def add_team_players(tournament_id, team_id):
    team = query('SELECT * FROM tournament_teams WHERE id=%s AND tournament_id=%s', (team_id, tournament_id), one=True)
    names = split_names(request.form.get('players'))
    if not team:
        flash('Team not found.', 'error')
    elif not names:
        flash('Enter at least one player name.', 'error')
    else:
        added, skipped = add_players_to_team(tournament_id, team_id, team['name'], names, request.form.get('role', 'Batter'))
        flash_added(added, skipped)
    return redirect(url_for('tournament_detail', tournament_id=tournament_id))


@app.route('/tournaments/<int:tournament_id>/players/<int:tp_id>/remove', methods=['POST'])
@login_required
def remove_team_player(tournament_id, tp_id):
    query('''DELETE FROM tournament_players WHERE id=%s AND team_id IN
        (SELECT id FROM tournament_teams WHERE tournament_id=%s)''', (tp_id, tournament_id), commit=True)
    flash('Player removed from the team.', 'success')
    return redirect(url_for('tournament_detail', tournament_id=tournament_id))


@app.route('/tournaments/<int:tournament_id>/teams/<int:team_id>/delete', methods=['POST'])
@login_required
def delete_tournament_team(tournament_id, team_id):
    query('DELETE FROM tournament_teams WHERE id=%s AND tournament_id=%s', (team_id, tournament_id), commit=True)
    flash('Team removed from the tournament.', 'success')
    return redirect(url_for('tournament_detail', tournament_id=tournament_id))


@app.route('/tournaments/<int:tournament_id>/delete', methods=['POST'])
@login_required
def delete_tournament(tournament_id):
    query('DELETE FROM tournaments WHERE id=%s', (tournament_id,), commit=True)
    flash('Tournament deleted. Its matches were kept.', 'success')
    return redirect(url_for('tournaments'))


def match_options():
    return query("SELECT id, team_a, team_b, match_date FROM matches ORDER BY match_date DESC, id DESC")


def optional_match_id(value):
    if not value:
        return None
    match_id = int(value)
    if not query('SELECT 1 AS ok FROM matches WHERE id=%s', (match_id,), one=True):
        raise ValueError('Selected match was not found.')
    return match_id


def require_player(value):
    player_id = int(value)
    if not query('SELECT 1 AS ok FROM players WHERE id=%s', (player_id,), one=True):
        raise ValueError('Selected player was not found.')
    return player_id


@app.route('/stats')
@login_required
def stats():
    players_list = query('SELECT id, name, country FROM players ORDER BY name')
    batting = query('''SELECT b.*, p.name, m.team_a, m.team_b, m.match_date FROM batting_stats b
        JOIN players p ON p.id=b.player_id LEFT JOIN matches m ON m.id=b.match_id
        ORDER BY b.id DESC LIMIT 30''')
    bowling = query('''SELECT w.*, p.name, m.team_a, m.team_b, m.match_date FROM bowling_stats w
        JOIN players p ON p.id=w.player_id LEFT JOIN matches m ON m.id=w.match_id
        ORDER BY w.id DESC LIMIT 30''')
    return render_template('stats.html', players=players_list, matches=match_options(), tournaments=query('SELECT * FROM tournaments ORDER BY name'), team_names=team_names(), batting=batting, bowling=bowling)


ROLES = ('Batter', 'Bowler', 'All-rounder', 'Wicketkeeper Batter')


def resolve_player(form):
    """Use an existing player, or create a new one when 'new' is chosen."""
    value = form.get('player_id', '')
    if value != 'new':
        return require_player(value)
    name = form.get('new_name', '').strip()[:100]
    country = form.get('new_country', '').strip()[:60]
    role = form.get('new_role', 'Batter')
    role = role if role in ROLES else 'Batter'
    if not name or not country:
        raise ValueError('Enter the new player name and country.')
    existing = query('SELECT id FROM players WHERE lower(name)=lower(%s) AND lower(country)=lower(%s)',
                     (name, country), one=True)
    if existing:
        return existing['id']
    row = query('INSERT INTO players(name,country,role) VALUES(%s,%s,%s) RETURNING id',
                (name, country, role), one=True, commit=True)
    return row['id']


def resolve_tournament(form):
    """Existing tournament id, None, or a newly created tournament when 'new' is chosen."""
    value = form.get('tournament_id', '')
    if not value:
        return None
    if value != 'new':
        tid = int(value)
        if not query('SELECT 1 AS ok FROM tournaments WHERE id=%s', (tid,), one=True):
            raise ValueError('Selected tournament was not found.')
        return tid
    name = form.get('new_tournament', '').strip()[:100]
    season = form.get('new_season', '').strip()[:20]
    if not name:
        raise ValueError('Enter the new tournament name.')
    existing = query("SELECT id FROM tournaments WHERE lower(name)=lower(%s) AND COALESCE(lower(season),'')=lower(%s)",
                     (name, season), one=True)
    if existing:
        return existing['id']
    return query('INSERT INTO tournaments(name,season) VALUES(%s,%s) RETURNING id', (name, season or None),
                 one=True, commit=True)['id']


def resolve_match(form):
    """Use an existing match, none, or create a new one with any two teams when 'new' is chosen."""
    value = form.get('match_id', '')
    if value != 'new':
        return optional_match_id(value)
    team_a = form.get('new_team_a', '').strip()[:60]
    team_b = form.get('new_team_b', '').strip()[:60]
    date_text = form.get('new_match_date') or _date.today().isoformat()
    if not team_a or not team_b:
        raise ValueError('Enter both team names for the new match.')
    if team_a.lower() == team_b.lower():
        raise ValueError('The two teams of the new match must be different.')
    try:
        datetime.strptime(date_text, '%Y-%m-%d')
    except ValueError:
        raise ValueError('Enter a valid date for the new match.')
    existing = query('SELECT id FROM matches WHERE lower(team_a)=lower(%s) AND lower(team_b)=lower(%s) AND match_date=%s',
                     (team_a, team_b, date_text), one=True)
    if existing:
        return existing['id']
    tournament_id = resolve_tournament(form)
    row = query('INSERT INTO matches(team_a,team_b,match_date,tournament_id) VALUES(%s,%s,%s,%s) RETURNING id',
                (team_a, team_b, date_text, tournament_id), one=True, commit=True)
    return row['id']


def friendly(exc, fallback):
    text = str(exc)
    return fallback if (not text or 'invalid literal' in text) else text


@app.route('/stats/batting/add', methods=['POST'])
@login_required
def add_batting():
    try:
        runs = to_int(request.form.get('runs'), 'Runs', 0, 10000)
        balls = to_int(request.form.get('balls'), 'Balls faced', 0, 100000)
        strike_rate = round(runs * 100 / balls, 2) if balls else 0
        if strike_rate >= 10000:
            raise ValueError('Runs and balls faced look inconsistent.')
        player_id = resolve_player(request.form)
        match_id = resolve_match(request.form)
        query('INSERT INTO batting_stats(player_id,match_id,runs,balls_faced,strike_rate) VALUES(%s,%s,%s,%s,%s)',
              (player_id, match_id, runs, balls, strike_rate), commit=True)
        flash('Batting record added.', 'success')
    except (TypeError, ValueError) as exc:
        flash(friendly(exc, 'Please check the batting values.'), 'error')
    return redirect(url_for('stats'))


@app.route('/stats/bowling/add', methods=['POST'])
@login_required
def add_bowling():
    try:
        wickets = to_int(request.form.get('wickets'), 'Wickets', 0, 1000)
        conceded = to_int(request.form.get('runs_conceded'), 'Runs conceded', 0, 100000)
        overs = parse_overs(request.form.get('overs'), 'Overs', Decimal('999.9'))
        player_id = resolve_player(request.form)
        match_id = resolve_match(request.form)
        query('INSERT INTO bowling_stats(player_id,match_id,wickets,runs_conceded,overs) VALUES(%s,%s,%s,%s,%s)',
              (player_id, match_id, wickets, conceded, overs), commit=True)
        flash('Bowling record added.', 'success')
    except (TypeError, ValueError) as exc:
        flash(friendly(exc, 'Please check the bowling values.'), 'error')
    return redirect(url_for('stats'))


@app.route('/stats/<kind>/<int:stat_id>/edit', methods=['GET', 'POST'])
@login_required
def edit_stat(kind, stat_id):
    table = {'batting': 'batting_stats', 'bowling': 'bowling_stats'}.get(kind)
    row = query(f'SELECT * FROM {table} WHERE id=%s', (stat_id,), one=True) if table else None
    if not row:
        flash('Record not found.', 'error')
        return redirect(url_for('stats'))
    values = row
    if request.method == 'POST':
        values = request.form
        try:
            if kind == 'batting':
                runs = to_int(request.form.get('runs'), 'Runs', 0, 10000)
                balls = to_int(request.form.get('balls'), 'Balls faced', 0, 100000)
                strike_rate = round(runs * 100 / balls, 2) if balls else 0
                if strike_rate >= 10000:
                    raise ValueError('Runs and balls faced look inconsistent.')
            else:
                wickets = to_int(request.form.get('wickets'), 'Wickets', 0, 1000)
                conceded = to_int(request.form.get('runs_conceded'), 'Runs conceded', 0, 100000)
                overs = parse_overs(request.form.get('overs'), 'Overs', Decimal('999.9'))
            player_id = require_player(request.form.get('player_id'))
            match_id = optional_match_id(request.form.get('match_id'))
            if kind == 'batting':
                query('UPDATE batting_stats SET player_id=%s,match_id=%s,runs=%s,balls_faced=%s,strike_rate=%s WHERE id=%s',
                      (player_id, match_id, runs, balls, strike_rate, stat_id), commit=True)
            else:
                query('UPDATE bowling_stats SET player_id=%s,match_id=%s,wickets=%s,runs_conceded=%s,overs=%s WHERE id=%s',
                      (player_id, match_id, wickets, conceded, overs, stat_id), commit=True)
            flash('Record updated.', 'success')
            return redirect(url_for('stats'))
        except (TypeError, ValueError) as exc:
            flash(friendly(exc, 'Please check the values.'), 'error')
    return render_template('stat_edit.html', kind=kind, f=values, stat_id=stat_id,
                           players=query('SELECT id, name, country FROM players ORDER BY name'), matches=match_options())


@app.route('/stats/<kind>/<int:stat_id>/delete', methods=['POST'])
@login_required
def delete_stat(kind, stat_id):
    table = {'batting': 'batting_stats', 'bowling': 'bowling_stats'}.get(kind)
    if not table:
        flash('Unknown record type.', 'error')
    else:
        query(f'DELETE FROM {table} WHERE id=%s', (stat_id,), commit=True)
        flash('Record deleted.', 'success')
    return redirect(url_for('stats'))


@app.route('/reports')
@login_required
def reports():
    rows = query('''SELECT p.name,p.country,COALESCE(SUM(b.runs),0) AS runs,
        COALESCE(ROUND(AVG(b.strike_rate)::numeric,1),0) AS strike_rate
        FROM players p LEFT JOIN batting_stats b ON b.player_id=p.id
        GROUP BY p.id ORDER BY runs DESC''')
    bowling_rows = query('''SELECT p.name,p.country,COALESCE(SUM(w.wickets),0) AS wickets,
        COALESCE(SUM(w.runs_conceded),0) AS runs_conceded,
        COALESCE(SUM(FLOOR(w.overs)*6 + ROUND((w.overs-FLOOR(w.overs))*10)),0) AS balls,
        ROUND(SUM(w.runs_conceded)*6.0 / NULLIF(SUM(FLOOR(w.overs)*6 + ROUND((w.overs-FLOOR(w.overs))*10)),0), 2) AS economy
        FROM players p LEFT JOIN bowling_stats w ON w.player_id=p.id
        GROUP BY p.id HAVING COUNT(w.id) > 0 OR p.role IN ('Bowler','All-rounder')
        ORDER BY wickets DESC, economy NULLS LAST, p.name''')
    for r in bowling_rows:
        r['overs'] = f"{r['balls'] // 6}.{r['balls'] % 6}"
    teams = query('''WITH t AS (
            SELECT team_a AS team, winner FROM matches WHERE status='Completed' AND team_a_runs IS NOT NULL
            UNION ALL
            SELECT team_b, winner FROM matches WHERE status='Completed' AND team_a_runs IS NOT NULL)
        SELECT team, COUNT(*) AS played,
            COUNT(*) FILTER (WHERE winner = team) AS won,
            COUNT(*) FILTER (WHERE winner IS NOT NULL AND winner <> team) AS lost,
            COUNT(*) FILTER (WHERE winner IS NULL) AS tied
        FROM t GROUP BY team ORDER BY won DESC, played, team''')
    return render_template('reports.html', rows=rows, bowling_rows=bowling_rows, teams=teams)


ensure_schema()

from features import register
register(app, query, login_required)

if __name__ == '__main__':
    app.run(debug=True)
