"""The site: sample leagues for anyone, real ones after signing in with Yahoo.

Switched on with DEMO_MODE=1. Sample leagues, teams and matchups are made up.
Player values come from data/demo_projections.csv, overlaid with a private
file of our projections that is kept out of git (DEMO_PROJECTIONS_FILE).
"""
import csv
import io
import json
import math
import os
import random
import statistics as st
from datetime import datetime, timedelta
from pathlib import Path

from flask import flash, jsonify, redirect, render_template, request, session, url_for
from flask_login import current_user, login_user

import accounts
import league
from league import CATS, KEYS
from models import db, User, League
from player_matching import normalize_name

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
        row['z'] = {}
    for k, column in values.items():
        mean, sd = st.mean(column), st.pstdev(column) or 1
        for row, x in zip(rows, column):
            row['z'][k] = (x - mean) / sd * (-1 if k == 'to' else 1)
    for row in rows:
        row['value'] = sum(row['z'].values())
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


def projection_pool():
    """Every projected player with per-category z-scores; value matches the rankings page."""
    rows, _, _ = rankings()
    pool = []
    for p in rows:
        player = {k: p[k] for k in ['name', 'team', *KEYS]}
        player.update(position=p['pos'], status=p['status'], mpg=p.get('mpg', 0),
                      games=int(p.get('games', 0)), total_value=round(p['value'], 2),
                      z_scores={c: round(p['z'][k], 2) for c, k in zip(CATS, KEYS)})
        for k in ('fga', 'fta'):
            if k in p:
                player[k] = p[k]
        pool.append(player)
    return pool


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
    pool = projection_pool()
    drafts = {}
    for lid, _, mine, _, slot, names in LEAGUES:
        order = names[1:]
        order.insert(slot - 1, mine)
        available = sorted(pool, key=lambda p: -p['total_value'])
        picks = []
        for rnd in range(1, 11):
            for team in (order if rnd % 2 else order[::-1]):
                # loose picks leave good players unclaimed, as real drafts do
                choices = min(12, len(available))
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
        picks, free_names = DRAFTS[lid]
        managers = dict(zip(names, ['Tejas'] + MANAGERS))
        teams = {n: dict(manager=managers[n], players=[by_name[p['player_name']] for p in picks if p['team_name'] == n])
                 for n in names}
        strength = {n: league.totals(t['players']) for n, t in teams.items()}
        for n, team in teams.items():
            pct = st.mean(st.mean(1 if v > 0.5 else 0 for v in league.matchup_score(strength[n], strength[o]).values())
                          for o in names if o != n)
            w = max(1, min(8, round(pct * 9 + rng.uniform(-1, 1))))
            team['record'] = tuple(map(int, record.split('-'))) if n == mine else (w, 9 - w, 0)
        opp = max((n for n in names if n != mine), key=lambda n: teams[n]['record'][0])
        # part of the week already played
        actual = {n: {c: v * (rng.uniform(.96, 1.04) if c.endswith('%') else rng.uniform(.42, .58))
                      for c, v in league.week_totals(teams[n]['players']).items()} for n in (mine, opp)}
        free = list(free_names)
        rng.shuffle(free)
        txns = []
        for i, team in enumerate([mine, opp, names[3], mine, names[5], names[2]]):
            txns.append(dict(type='Add/Drop', timestamp=f'Dec {12 - i * 2:02d}', team=team, is_my_team=team == mine,
                             players=[dict(name=free.pop(), transaction_type='add'),
                                      dict(name=free.pop(), transaction_type='drop')]))
        rostered = {p['player_name'] for p in picks}
        db_data[lid] = league.view(lid, lname, mine, teams, opp, 10, actual, txns, picks,
                                   [p for p in pool if p['name'] not in rostered])
    return db_data


DRAFTS = draft_leagues()
DEMO_LEAGUES = build_leagues(projection_pool())


def front_page():
    """Front page, drawn from the sample leagues as this visitor's numbers score them."""
    saved = League.query.filter_by(user_id=User.query.filter_by(google_id='demo').one().id).order_by(League.id).all()
    counts = {}
    for league in saved:
        for p in json.loads(league.roster):
            counts[p['name']] = counts.get(p['name'], 0) + 1
    holdings = sorted(({'name': n, 'count': c} for n, c in counts.items()), key=lambda h: -h['count'])[:5]
    return render_template('landing.html', matchup=json.loads(saved[0].matchup), league_name=saved[0].league_name,
                           holdings=holdings, league_count=len(saved), top=rankings()[0][:10])


def demo_drafts():
    """Stands in for the live Yahoo draft lookup."""
    hidden = request.args.get('hidden_leagues', '').split(',')
    saved = League.query.filter_by(user_id=current_user.id).order_by(League.id).all()
    drafts = [json.loads(x.free_agents)['draft'] for x in saved if x.league_id not in hidden]
    drafts = [d for d in drafts if d['draft_results']]
    mine = {}
    for draft in drafts:
        for pick in draft['draft_results']:
            if pick['is_my_pick']:
                mine.setdefault(pick['player_name'].lower(), []).append({**pick, 'league_id': draft['league_id']})
    return jsonify({'draft_data': drafts, 'player_draft_info': mine, 'total_leagues': len(drafts)})


def init_demo(app):
    app.config.update(MAX_CONTENT_LENGTH=64 * 1024, SESSION_COOKIE_SAMESITE='Lax',
                      SESSION_COOKIE_SECURE=bool(os.getenv('RENDER')),
                      PERMANENT_SESSION_LIFETIME=timedelta(days=30))
    with app.app_context():
        db.create_all()
        user = User.query.filter_by(google_id='demo').first()
        if not user:
            user = User(google_id='demo', email='demo@example.com', name='Demo',
                        yahoo_connected=True, last_sync=datetime.utcnow())
            db.session.add(user)
            db.session.flush()
        accounts.save_leagues(user, DEMO_LEAGUES)

    app.add_url_rule('/projections', 'projections', projections_page)
    app.view_functions['api_draft_results'] = demo_drafts
    accounts.init_accounts(app, projection_pool)
