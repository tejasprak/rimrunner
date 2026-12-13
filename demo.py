"""Demo mode (DEMO_MODE=1): sample leagues, auto-login, no Yahoo or Google needed.

Leagues, teams and matchups are made up. Player values come from
data/demo_projections.csv, optionally overlaid with a private file that is kept
out of git (DEMO_PROJECTIONS_FILE), then with the CSV a visitor uploads.
"""
import csv
import io
import json
import math
import os
import random
import secrets
import statistics as st
from datetime import datetime
from pathlib import Path

from urllib.parse import urlsplit

import pandas as pd
from flask import current_app, flash, jsonify, redirect, render_template, request, session, url_for
from flask_login import current_user, login_user

from models import db, User, League
from player_matching import normalize_name

CATS = ['PTS', 'REB', 'AST', 'STL', 'BLK', '3PM', 'FG%', 'FT%', 'TO']
KEYS = ['pts', 'reb', 'ast', 'stl', 'blk', 'tpm', 'fg_pct', 'ft_pct', 'to']
SAMPLE_CSV = Path(__file__).parent / 'data' / 'demo_projections.csv'
ALIASES = {
    'name': ('name', 'player', 'player_name'),
    'pts': ('pts', 'points', 'p/g', 'ppg'),
    'reb': ('reb', 'rebounds', 'r/g', 'rpg'),
    'ast': ('ast', 'assists', 'a/g', 'apg'),
    'stl': ('stl', 'steals', 's/g', 'st'),
    'blk': ('blk', 'blocks', 'b/g'),
    'tpm': ('tpm', '3pm', '3/g', '3ptm', 'threes'),
    'fg_pct': ('fg_pct', 'fg%'),
    'ft_pct': ('ft_pct', 'ft%'),
    'to': ('to', 'tov', 'to/g', 'turnovers'),
    'games': ('gp', 'g', 'games'),
    'mpg': ('mpg', 'm/g', 'min'),
    'fga': ('fga',),
    'fta': ('fta',),
}
# Render mounts secret files here. Never served to visitors.
PRIVATE_CSV = Path(os.getenv('DEMO_PROJECTIONS_FILE', '/etc/secrets/demo_projections.csv'))
MAX_UPLOAD_BYTES = 1024 * 1024
MAX_VISITORS = 100
MIN_MATCHED = 20


def parse_projections(text):
    """Return {normalized name: stats} from a projections CSV. Raises ValueError."""
    reader = csv.DictReader(io.StringIO(text))
    headers = {h.strip().lower(): h for h in reader.fieldnames or [] if h}
    columns = {key: next((headers[a] for a in names if a in headers), None)
               for key, names in ALIASES.items()}
    missing = [key for key in ['name', *KEYS] if not columns[key]]
    if missing:
        raise ValueError('Missing columns: ' + ', '.join(missing))

    players = {}
    for row in reader:
        name = (row[columns['name']] or '').strip()
        if not name:
            continue
        stats = {}
        for key in [*KEYS, 'games', 'mpg', 'fga', 'fta']:
            if not columns[key]:
                continue
            try:
                value = float((row[columns[key]] or '').strip().rstrip('%'))
            except ValueError:
                raise ValueError(f'Line {reader.line_num}: "{key}" is not a number')
            if not math.isfinite(value) or not 0 <= value <= 1000:
                raise ValueError(f'Line {reader.line_num}: "{key}" is out of range')
            if key in ('fg_pct', 'ft_pct') and value > 1:
                value /= 100
            stats[key] = value
        players[normalize_name(name)] = stats
    return players


def private_projections():
    if not PRIVATE_CSV.is_file():
        return {}
    try:
        return parse_projections(PRIVATE_CSV.read_text(encoding='utf-8-sig'))
    except (ValueError, csv.Error) as e:
        print(f'Ignoring {PRIVATE_CSV}: {e}')
        return {}


def player_labels():
    """Display name, team, position and notes by normalized name; private file wins."""
    labels = {}
    for path in (SAMPLE_CSV, PRIVATE_CSV):
        if not path.is_file():
            continue
        try:
            with path.open(encoding='utf-8-sig', newline='') as f:
                for row in csv.DictReader(f):
                    row = {(k or '').strip().lower(): (v or '').strip() for k, v in row.items() if k}
                    name = next((row[a] for a in ALIASES['name'] if row.get(a)), '')
                    if name:
                        labels[normalize_name(name)] = {**row, 'name': name}
        except (UnicodeDecodeError, csv.Error) as e:
            print(f'Ignoring {path}: {e}')
    return labels


def rankings():
    """The published projections ranked by 9-category value, and the date they were made."""
    private = private_projections()
    stats = private or parse_projections(SAMPLE_CSV.read_text(encoding='utf-8'))
    labels = player_labels()
    rows = [dict(p) for p in stats.values()]
    for row, key in zip(rows, stats):
        label = labels.get(key, {})
        row.update(name=label.get('name', key), team=label.get('team', ''), pos=label.get('pos', ''),
                   status={'out': 'Out', 'questionable': 'Questionable'}.get(label.get('news'), ''))

    # A percentage counts for more on more attempts; attempts are estimated if the file lacks them
    values = {k: [p[k] for p in rows] for k in KEYS}
    for pct, attempts, per_point in (('fg_pct', 'fga', 0.78), ('ft_pct', 'fta', 0.24)):
        volume = [p.get(attempts, p['pts'] * per_point) for p in rows]
        average = sum(p[pct] * v for p, v in zip(rows, volume)) / (sum(volume) or 1)
        values[pct] = [(p[pct] - average) * v for p, v in zip(rows, volume)]
    for row in rows:
        row['value'] = 0
    for k, column in values.items():
        mean, sd = st.mean(column), st.pstdev(column) or 1
        for row, x in zip(rows, column):
            row['value'] += (x - mean) / sd * (-1 if k == 'to' else 1)
    rows.sort(key=lambda p: -p['value'])
    for rank, row in enumerate(rows, 1):
        row['rank'] = rank

    try:
        made = datetime.strptime(labels[next(iter(private))]['as_of'], '%Y-%m-%d')
        as_of = f'{made:%B} {made.day}, {made.year}'
    except (StopIteration, KeyError, ValueError):
        as_of = ''
    return rows, bool(private), as_of


def projections_page():
    rows, real, as_of = rankings()
    return render_template('projections.html', players=rows, real=real, as_of=as_of)


def build_pool(overrides=None):
    """Sample players, with private then visitor numbers laid over them, plus z-scores."""
    private = private_projections()
    base = parse_projections(SAMPLE_CSV.read_text(encoding='utf-8'))
    with SAMPLE_CSV.open(encoding='utf-8', newline='') as f:
        labels = {normalize_name(r['name']): r for r in csv.DictReader(f)}
    pool = []
    for key, stats in base.items():
        row = labels[key]
        player = dict(name=row['name'], team=row['team'], position=row['pos'],
                      **{**stats, **private.get(key, {}), **(overrides or {}).get(key, {})})
        player['games'] = int(player['games'])
        pool.append(player)

    # z-scores (turnovers negated: fewer is better)
    mean = {k: st.mean(p[k] for p in pool) for k in KEYS}
    sd = {k: st.pstdev(p[k] for p in pool) or 1 for k in KEYS}
    for p in pool:
        p['z_scores'] = {c: round((p[k] - mean[k]) / sd[k] * (-1 if c == 'TO' else 1), 2)
                         for c, k in zip(CATS, KEYS)}
        p['total_value'] = round(sum(p['z_scores'].values()), 2)
    return pool


def totals(roster):
    out = {c: sum(p[k] for p in roster) for c, k in zip(CATS, KEYS)}
    out['FG%'] = st.mean(p['fg_pct'] for p in roster)
    out['FT%'] = st.mean(p['ft_pct'] for p in roster)
    return out

def matchup_score(a, b):
    """Same fractional scoring as analytics.simulate_matchup."""
    cats = {}
    for c in CATS:
        x, y = a[c], b[c]
        if c == 'TO':
            x, y = y, x
        share = 0.5 + 0.5 * (x - y) / (abs(x) + abs(y))
        cats[c] = 0.5 if x == y else (share if x > y else 1 - (0.5 + 0.5 * (y - x) / (x + y)))
    return cats


LEAGUES = [
    ('demo.l.1', 'Downtown Dynasty', 'Splash Uncles', '7-2-0', 1,
     ['Splash Uncles', 'Glass Cleaners', 'Pick and Rollers', 'Full Court Stress', 'Buckets & Co', 'The Sixth Men', 'Brick Layers', 'Triple Double Trouble']),
    ('demo.l.2', 'Office Hoops League', 'Rim Protectors', '5-4-0', 2,
     ['Rim Protectors', 'Synergy Sinkers', 'Quarterly Dunks', 'Out of Office', 'Deadline Buzzer', 'Reply All-Stars', 'Coffee Break Ballers', 'PTO Posterizers']),
    ('demo.l.3', 'College Friends Cup', 'Fadeaway Club', '6-2-1', 3,
     ['Fadeaway Club', 'Dorm Room Dimes', 'Late Night Layups', 'Alumni Airballs', 'Study Hall Swats', 'Campus Crossovers', 'Ramen Rebounders', 'Final Exam Flops']),
]
MANAGERS = ['Alex', 'Priya', 'Marcus', 'Dana', 'Kenji', 'Sofia', 'Omar']


def draft_leagues():
    """Noisy snake draft from the sample values. Rosters never change with uploads."""
    rng = random.Random(7)
    pool = build_pool()
    drafts = {}
    for lid, _, mine, _, slot, names in LEAGUES:
        order = names[1:]
        order.insert(slot - 1, mine)
        available = sorted(pool, key=lambda p: -p['total_value'])
        picks = []
        for rnd in range(1, 11):
            for team in (order if rnd % 2 else order[::-1]):
                choices = 1 if team == mine else min(5, len(available))
                player = available.pop(rng.randrange(choices))
                picks.append(dict(pick_number=len(picks) + 1, round=rnd, player_name=player['name'],
                                  team_name=team, is_my_pick=team == mine))
        drafts[lid] = (picks, [p['name'] for p in available])
    return drafts


def build_leagues(pool):
    by_name = {p['name']: p for p in pool}
    db_data = {}
    for lid, lname, mine, record, _, names in LEAGUES:
        rng = random.Random(lid)
        picks, free_agents = DRAFTS[lid]
        rosters = {n: [by_name[p['player_name']] for p in picks if p['team_name'] == n] for n in names}
        manager = dict(zip(names, ['Tejas'] + MANAGERS))
        tot = {n: totals(r) for n, r in rosters.items()}
        cm = {c: st.mean(t[c] for t in tot.values()) for c in CATS}
        cs = {c: st.pstdev(t[c] for t in tot.values()) or 1 for c in CATS}
        teams = []
        for n in names:
            z = {c: round((tot[n][c] - cm[c]) / cs[c] * (-1 if c == 'TO' else 1), 2) for c in CATS}
            pct = st.mean(st.mean(1 if v > 0.5 else 0 for v in matchup_score(tot[n], tot[o]).values())
                          for o in names if o != n)
            if n == mine:
                w, l, t = map(int, record.split('-'))
            else:
                w = max(1, min(8, round(pct * 9 + rng.uniform(-1, 1)))); t = 0; l = 9 - w
            teams.append(dict(team_name=n, manager=manager[n], wins=w, losses=l, ties=t,
                              win_pct=round(pct, 3), projected_win_pct=round(pct, 3), z_scores=z))
        teams.sort(key=lambda t: -t['win_pct'])
        standings = [dict(rank=i + 1, **{k: t[k] for k in ('team_name', 'manager', 'wins', 'losses', 'ties')})
                     for i, t in enumerate(sorted(teams, key=lambda t: (-t['wins'], -t['win_pct'])))]

        opp = next(t['team_name'] for t in teams if t['team_name'] != mine)
        # weekly lines: ~3.4 games per player, half already played
        def week(team):
            proj = {c: tot[team][c] * (1 if c.endswith('%') else 3.4) for c in CATS}
            act = {c: proj[c] * (rng.uniform(.96, 1.04) if c.endswith('%') else rng.uniform(.42, .58)) for c in CATS}
            return proj, act
        mp, ma = week(mine); op, oa = week(opp)
        fmt = lambda c, v: round(v, 3) if c.endswith('%') else round(v)
        score = matchup_score(mp, op)
        cats = [dict(category=c, my_score=round(score[c], 2), opp_score=round(1 - score[c], 2),
                     my_actual=fmt(c, ma[c]), my_projected=fmt(c, mp[c]),
                     opp_actual=fmt(c, oa[c]), opp_projected=fmt(c, op[c])) for c in CATS]
        total = round(sum(score.values()), 2)
        matchup = dict(week=10, has_live_stats=True, scored_on='projected', categories=cats,
                       my_team=dict(name=mine, manager='Tejas'), opponent=dict(name=opp, manager=manager[opp]),
                       total_score=dict(my_score=total, opp_score=round(9 - total, 2)))

        free = list(free_agents)
        rng.shuffle(free)
        txns = []
        for i, team in enumerate([mine, opp, names[3], mine, names[5], names[2]]):
            txns.append(dict(type='Add/Drop', timestamp=f'Dec {12 - i * 2:02d}, {rng.randint(1, 11)}:{rng.randint(10, 59)} PM',
                             team=team, is_my_team=team == mine,
                             players=[dict(name=free.pop(), transaction_type='add'),
                                      dict(name=free.pop(), transaction_type='drop')]))

        rank = [t['team_name'] for t in teams].index(mine) + 1
        db_data[lid] = dict(
            card=dict(league_id=lid, league_name=lname, my_team_name=mine, my_team_record=record,
                      projected_rank=rank, projected_win_pct=teams[rank - 1]['win_pct']),
            detail=dict(league_id=lid, league_name=lname, my_team_name=mine, standings=standings,
                        transactions=txns, current_matchup=matchup, free_agents=[], team_z_scores=teams,
                        my_team_analysis=dict(team_name=mine, record=record, players=rosters[mine], error=None)),
            draft=dict(league_id=lid, league_name=lname, draft_results=picks))
    return db_data


DRAFTS = draft_leagues()
DEMO_LEAGUES = build_leagues(build_pool())


BLOCKED = {'auth_google', 'auth_google_callback', 'upload_projections', 'settings', 'logout',
           'admin_bypass', 'api_leagues', 'api_projections'}
# Open to a visitor's own account, never to the shared demo account
YAHOO_ONLY = {'auth_yahoo', 'callback', 'sync_leagues', 'sync_process'}
UPLOADS = Path('sessions')


def _upload_path(token):
    return UPLOADS / f'projections-{token}.json'


def _visitor_upload():
    path = _upload_path(session.get('demo_token', ''))
    return json.loads(path.read_text()) if path.is_file() else {}


def yahoo_frame():
    """The visitor's projections in the column layout the Yahoo analysis expects."""
    labels = player_labels()
    stats = parse_projections(SAMPLE_CSV.read_text(encoding='utf-8'))
    for extra in (private_projections(), _visitor_upload()):
        for key, row in extra.items():
            stats[key] = {**stats.get(key, {}), **row}

    mean = {k: st.mean(p[k] for p in stats.values()) for k in KEYS}
    sd = {k: st.pstdev(p[k] for p in stats.values()) or 1 for k in KEYS}
    short = dict(zip(KEYS, ['p/g', 'r/g', 'a/g', 's/g', 'b/g', '3/g', 'fg%', 'ft%', 'to/g']))
    rows = []
    for key, p in stats.items():
        label = labels.get(key, {})
        games = p.get('games', 70)
        row = {'Name': label.get('name', key), 'Team': label.get('team', ''),
               'Pos': label.get('pos', ''), 'g': games, 'm/g': p.get('mpg', 0)}
        for cat, k in zip(CATS, KEYS):
            row[short[k]] = p[k]
            row[cat + '_z'] = (p[k] - mean[k]) / sd[k] * (-1 if cat == 'TO' else 1)
            if not cat.endswith('%'):
                row[cat] = p[k] * games
        # Attempts only weight team percentages; estimated from scoring if not given
        row['FGA'] = p.get('fga', p['pts'] * 0.78) * games
        row['FTA'] = p.get('fta', p['pts'] * 0.24) * games
        rows.append(row)
    return pd.DataFrame(rows)


def clean_names(value):
    """Team and league names are typed by strangers and end up in innerHTML."""
    table = str.maketrans({'<': '‹', '>': '›', '"': '”', '`': '’'})

    if isinstance(value, str):
        return value.translate(table)
    if isinstance(value, list):
        return [clean_names(v) for v in value]
    if isinstance(value, dict):
        return {clean_names(k): clean_names(v) for k, v in value.items()}
    return value


def clean_league(league):
    for field in ('league_name', 'my_team_name', 'my_team_record'):
        setattr(league, field, clean_names(getattr(league, field)))
    for field in ('standings', 'team_projections', 'roster', 'transactions', 'matchup'):
        setattr(league, field, json.dumps(clean_names(json.loads(getattr(league, field)))))


def yahoo_ready():
    return bool(current_app.config.get('YAHOO_READY'))


def front_page():
    """Front page, drawn from the sample leagues as this visitor's numbers score them."""
    saved = League.query.filter_by(user_id=current_user.id).order_by(League.id).all()
    if current_user.yahoo_access_token or not saved:
        saved = League.query.filter_by(user_id=User.query.filter_by(google_id='demo').one().id).order_by(League.id).all()
    counts = {}
    for league in saved:
        for p in json.loads(league.roster):
            counts[p['name']] = counts.get(p['name'], 0) + 1
    holdings = sorted(({'name': n, 'count': c} for n, c in counts.items()), key=lambda h: -h['count'])[:5]
    return render_template('landing.html', matchup=json.loads(saved[0].matchup), league_name=saved[0].league_name,
                           holdings=holdings, league_count=len(saved), top=rankings()[0][:10])


def _save_leagues(user, leagues):
    League.query.filter_by(user_id=user.id).delete()
    for data in leagues.values():
        card, detail = data['card'], data['detail']
        records = {t['team_name']: t for t in detail['standings']}
        teams = [{**t, **{k: records[t['team_name']][k] for k in ('wins', 'losses', 'ties')}}
                 for t in detail['team_z_scores']]
        db.session.add(League(
            user_id=user.id,
            league_id=card['league_id'],
            league_name=card['league_name'],
            my_team_name=card['my_team_name'],
            my_team_record=card['my_team_record'],
            standings=json.dumps(teams),
            team_projections=json.dumps(teams),
            roster=json.dumps(detail['my_team_analysis']['players']),
            transactions=json.dumps(detail['transactions']),
            matchup=json.dumps(detail['current_matchup']),
            free_agents=json.dumps([]),
        ))
    db.session.commit()


def _demo_user(google_id):
    user = User.query.filter_by(google_id=google_id).first()
    if user:
        return user
    user = User(google_id=google_id, email=f'{google_id}@example.com', name='Demo',
                yahoo_connected=True, last_sync=datetime.utcnow())
    db.session.add(user)
    db.session.flush()
    return user


def _forget(user, token):
    """Remove a visitor's leagues, Yahoo tokens and uploaded numbers."""
    _upload_path(token).unlink(missing_ok=True)
    db.session.delete(user)


def _prune_visitors():
    old = (User.query.filter(User.google_id.like('visitor-%'))
           .order_by(User.last_login.desc()).offset(MAX_VISITORS).all())
    for user in old:
        _forget(user, user.google_id.removeprefix('visitor-'))
    db.session.commit()


def _visitor():
    """The account private to this browser, created with the sample leagues."""
    # A random token, not the row id, ties a browser to its data
    session.setdefault('demo_token', secrets.token_hex(16))
    google_id = 'visitor-' + session['demo_token']
    is_new = not User.query.filter_by(google_id=google_id).first()
    user = _demo_user(google_id)
    user.last_login = datetime.utcnow()
    if is_new:
        user.yahoo_connected, user.last_sync = True, None
        _save_leagues(user, DEMO_LEAGUES)
    db.session.commit()
    login_user(user)
    _prune_visitors()
    return user


def _upload():
    upload = request.files.get('projections_file')
    try:
        if not upload or not upload.filename:
            raise ValueError('Choose a CSV file first.')
        players = parse_projections(upload.read().decode('utf-8-sig'))
        rostered = {normalize_name(p['player_name']) for picks, _ in DRAFTS.values() for p in picks}
        matched = len(rostered & players.keys())
        live = bool(current_user.yahoo_access_token)
        if not live and matched < MIN_MATCHED:
            raise ValueError(f'Only {matched} rostered players matched by name. '
                             'Check that the name column holds full player names.')
    except UnicodeDecodeError:
        flash('That file is not a UTF-8 CSV.', 'error')
    except (ValueError, csv.Error) as e:
        flash(str(e), 'error')
    else:
        user = _visitor()
        UPLOADS.mkdir(exist_ok=True)
        _upload_path(session['demo_token']).write_text(json.dumps(players))
        if live:
            return redirect(url_for('sync_leagues'))
        _save_leagues(user, build_leagues(build_pool(players)))
        flash(f'Recalculated with your numbers: {matched} of {len(rostered)} rostered players matched. '
              'Anyone unmatched keeps the default values.', 'success')
    return redirect(url_for('index'))


def _connect():
    if not yahoo_ready():
        flash('Yahoo sign-in is not switched on for this site yet.', 'error')
        return redirect(url_for('index'))
    # The sign-in cookie has to live on the host Yahoo sends people back to
    home = urlsplit(current_app.config['YAHOO_REDIRECT_URI'])
    if home.netloc and home.netloc != request.host:
        return redirect(f'{home.scheme}://{home.netloc}/')
    _visitor()
    return redirect(url_for('auth_yahoo'))


def _reset():
    token = session.pop('demo_token', None)
    user = User.query.filter_by(google_id=f'visitor-{token}').first()
    login_user(User.query.filter_by(google_id='demo').one())
    if user:
        _forget(user, token)
        db.session.commit()
    for path in UPLOADS.glob(f"{session.pop('session_id', '-none-')}*"):
        path.unlink(missing_ok=True)
    return redirect(url_for('index'))


def _draft_results():
    """Stands in for the live Yahoo draft lookup."""
    hidden = request.args.get('hidden_leagues', '').split(',')
    drafts = [d['draft'] for key, d in DEMO_LEAGUES.items() if key not in hidden]
    mine = {}
    for draft in drafts:
        for pick in draft['draft_results']:
            if pick['is_my_pick']:
                mine.setdefault(pick['player_name'].lower(), []).append(
                    {**pick, 'league_id': draft['league_id']})
    return jsonify({'draft_data': drafts, 'player_draft_info': mine, 'total_leagues': len(drafts)})


def init_demo(app):
    app.config['MAX_CONTENT_LENGTH'] = MAX_UPLOAD_BYTES
    with app.app_context():
        db.create_all()
        _save_leagues(_demo_user('demo'), DEMO_LEAGUES)

    @app.errorhandler(413)
    def too_large(_):
        flash('That file is over 1 MB.', 'error')
        return redirect(url_for('index'))

    app.add_url_rule('/projections', 'projections', projections_page)
    app.add_url_rule('/demo/upload', 'demo_upload', _upload, methods=['POST'])
    app.add_url_rule('/demo/reset', 'demo_reset', _reset, methods=['POST'])
    app.add_url_rule('/demo/connect', 'demo_connect', _connect, methods=['POST'])
    app.config.update(SESSION_COOKIE_SAMESITE='Lax', SESSION_COOKIE_SECURE=bool(os.getenv('RENDER')))

    app.context_processor(lambda: {'yahoo_ready': yahoo_ready()})

    @app.before_request
    def demo_guard():
        if request.endpoint in BLOCKED:
            return redirect(url_for('index'))
        if request.endpoint == 'static':
            return
        allowed = {'demo', 'visitor-' + session.get('demo_token', '')}
        if not current_user.is_authenticated or current_user.google_id not in allowed:
            login_user(User.query.filter_by(google_id='demo').one())
        if request.endpoint in YAHOO_ONLY and (current_user.google_id == 'demo' or not yahoo_ready()):
            return redirect(url_for('index'))

    yahoo_drafts = app.view_functions['api_draft_results']
    def draft_results():
        if not current_user.yahoo_access_token:
            return _draft_results()
        response = app.make_response(yahoo_drafts())
        response.set_data(json.dumps(clean_names(response.get_json())))
        return response

    app.view_functions['api_draft_results'] = draft_results
