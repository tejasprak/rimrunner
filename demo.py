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

from flask import Response, flash, jsonify, redirect, request, session, url_for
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
        for key in [*KEYS, 'games', 'mpg']:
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
        matchup = dict(week=10, has_live_stats=True, categories=cats,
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


BLOCKED = {'auth_google', 'auth_google_callback', 'auth_yahoo', 'callback', 'sync_leagues',
           'sync_process', 'upload_projections', 'settings', 'logout', 'admin_bypass',
           'api_leagues', 'api_projections'}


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


def _prune_visitors():
    old = (User.query.filter(User.google_id.like('visitor-%'))
           .order_by(User.last_login.desc()).offset(MAX_VISITORS).all())
    for user in old:
        db.session.delete(user)
    db.session.commit()


def _upload():
    upload = request.files.get('projections_file')
    try:
        if not upload or not upload.filename:
            raise ValueError('Choose a CSV file first.')
        players = parse_projections(upload.read().decode('utf-8-sig'))
        rostered = {normalize_name(p['player_name']) for picks, _ in DRAFTS.values() for p in picks}
        matched = len(rostered & players.keys())
        if matched < MIN_MATCHED:
            raise ValueError(f'Only {matched} rostered players matched by name. '
                             'Start from the sample CSV to see the expected format.')
        leagues = build_leagues(build_pool(players))
    except UnicodeDecodeError:
        flash('That file is not a UTF-8 CSV.', 'error')
    except (ValueError, csv.Error) as e:
        flash(str(e), 'error')
    else:
        # A random token, not the row id, ties a browser to its numbers
        session.setdefault('demo_token', secrets.token_hex(16))
        user = _demo_user('visitor-' + session['demo_token'])
        user.last_login = datetime.utcnow()
        _save_leagues(user, leagues)
        _prune_visitors()
        login_user(user)
        flash(f'Recalculated with your numbers: {matched} of {len(rostered)} rostered players matched. '
              'Anyone unmatched keeps the sample values.', 'success')
    return redirect(url_for('index'))


def _reset():
    session.pop('demo_token', None)
    login_user(User.query.filter_by(google_id='demo').one())
    return redirect(url_for('index'))


def _sample_csv():
    return Response(SAMPLE_CSV.read_text(encoding='utf-8'), mimetype='text/csv',
                    headers={'Content-Disposition': 'attachment; filename=rimrunner-sample.csv'})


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

    app.add_url_rule('/demo/upload', 'demo_upload', _upload, methods=['POST'])
    app.add_url_rule('/demo/reset', 'demo_reset', _reset, methods=['POST'])
    app.add_url_rule('/demo/sample.csv', 'demo_sample', _sample_csv)

    @app.before_request
    def demo_guard():
        if request.endpoint in BLOCKED:
            return redirect(url_for('index'))
        if request.endpoint == 'static':
            return
        allowed = {'demo', 'visitor-' + session.get('demo_token', '')}
        if not current_user.is_authenticated or current_user.google_id not in allowed:
            login_user(User.query.filter_by(google_id='demo').one())

    app.view_functions['api_draft_results'] = _draft_results
