"""Demo mode (DEMO_MODE=1): sample leagues, auto-login, no Yahoo or Google needed.

All numbers are illustrative sample data, not real projections.
"""
import json
import random
import statistics as st
from datetime import datetime

from flask import jsonify, redirect, request, url_for
from flask_login import current_user, login_user

from models import db, User, League

rng = random.Random(7)
CATS = ['PTS', 'REB', 'AST', 'STL', 'BLK', '3PM', 'FG%', 'FT%', 'TO']

# name team pos pts reb ast stl blk 3pm fg ft to  (illustrative, not real projections)
RAW = """
Nikola Jokic,DEN,C,28.5,12.6,9.8,1.6,0.7,1.6,.575,.820,3.3
Shai Gilgeous-Alexander,OKC,PG,31.4,5.3,6.3,1.8,1.0,1.9,.525,.895,2.4
Victor Wembanyama,SAS,C,25.8,11.4,3.7,1.2,3.6,2.9,.485,.825,3.2
Luka Doncic,LAL,PG,30.2,8.4,8.0,1.6,0.5,3.4,.465,.780,3.7
Giannis Antetokounmpo,MIL,PF,29.6,11.2,6.1,1.0,1.1,0.4,.600,.640,3.2
Anthony Davis,DAL,C,24.1,11.3,3.3,1.2,2.0,0.6,.520,.790,2.1
Jayson Tatum,BOS,SF,26.4,8.3,5.4,1.1,0.6,3.2,.455,.820,2.7
Tyrese Haliburton,IND,PG,19.8,3.6,9.6,1.4,0.6,3.0,.470,.855,1.8
Cade Cunningham,DET,PG,26.0,6.2,9.2,1.1,0.8,2.1,.462,.840,4.0
Anthony Edwards,MIN,SG,28.0,5.5,4.4,1.2,0.6,4.0,.450,.835,3.0
Karl-Anthony Towns,NYK,C,23.9,12.4,3.0,1.0,0.7,2.0,.520,.830,2.7
Domantas Sabonis,SAC,C,18.8,13.4,6.2,0.8,0.4,0.9,.570,.755,2.8
Devin Booker,PHX,SG,26.2,4.1,6.8,0.9,0.3,2.3,.462,.885,2.9
Trae Young,WAS,PG,23.8,3.1,11.0,1.1,0.2,2.8,.415,.875,4.4
Kevin Durant,HOU,SF,26.1,5.8,4.5,0.8,1.2,2.4,.520,.860,3.0
Stephen Curry,GSW,PG,25.3,4.3,5.8,1.1,0.4,4.4,.448,.925,2.8
LaMelo Ball,CHA,PG,24.0,5.0,7.6,1.2,0.3,3.7,.425,.840,3.4
Donovan Mitchell,CLE,SG,25.9,4.4,5.2,1.4,0.3,3.5,.452,.855,2.4
James Harden,LAC,PG,22.0,5.3,8.5,1.3,0.7,3.0,.420,.880,3.8
Jalen Brunson,NYK,PG,27.0,3.2,6.9,0.9,0.1,2.4,.478,.840,2.5
Evan Mobley,CLE,PF,19.2,9.2,3.6,0.9,1.8,1.2,.545,.720,2.0
Alperen Sengun,HOU,C,21.0,10.1,5.6,1.2,1.0,0.5,.505,.700,2.9
Jalen Williams,OKC,SF,21.0,5.2,5.3,1.5,0.7,1.7,.482,.805,2.2
Scottie Barnes,TOR,SF,19.6,8.0,5.9,1.4,1.3,1.0,.460,.780,2.6
Paolo Banchero,ORL,PF,24.6,7.7,4.9,0.8,0.6,1.7,.455,.740,3.1
Chet Holmgren,OKC,C,16.8,8.4,2.1,0.7,2.2,1.6,.515,.775,1.7
Pascal Siakam,IND,PF,22.0,6.9,3.8,1.0,0.5,1.5,.505,.720,1.9
Tyrese Maxey,PHI,PG,27.4,3.7,6.7,1.8,0.6,3.2,.455,.885,2.4
Bam Adebayo,MIA,C,18.2,9.8,3.9,1.2,0.8,1.3,.470,.775,2.1
Damian Lillard,POR,PG,21.5,4.2,6.4,1.0,0.2,3.2,.432,.915,2.7
De'Aaron Fox,SAS,PG,21.2,3.9,6.5,1.3,0.3,1.8,.472,.790,2.6
Jamal Murray,DEN,PG,22.4,4.2,6.4,1.1,0.5,2.9,.470,.880,2.3
Jaren Jackson Jr.,UTA,PF,21.4,5.8,1.9,1.1,1.6,2.2,.475,.790,2.0
Kyrie Irving,DAL,PG,23.0,4.4,4.8,1.3,0.5,2.9,.470,.915,2.2
Amen Thompson,HOU,SG,16.4,7.9,4.9,1.5,0.9,0.3,.545,.710,2.2
Franz Wagner,ORL,SF,23.2,5.6,4.6,1.2,0.4,1.8,.465,.855,2.3
Walker Kessler,UTA,C,12.4,11.8,1.6,0.6,2.5,0.1,.665,.540,1.5
Ivica Zubac,LAC,C,15.8,11.8,2.4,0.7,1.1,0.0,.615,.690,1.7
Jaylen Brown,BOS,SG,25.0,6.1,4.6,1.1,0.4,2.2,.465,.770,2.9
Derrick White,BOS,SG,16.8,4.4,4.9,1.0,1.1,3.1,.435,.855,1.7
Dyson Daniels,ATL,SG,13.6,5.6,5.0,2.8,0.6,1.0,.490,.650,2.0
Jalen Johnson,ATL,PF,21.6,10.2,7.0,1.4,0.6,1.5,.505,.745,3.2
Josh Giddey,CHI,PG,17.2,8.4,7.8,1.3,0.6,1.7,.458,.780,3.0
Zion Williamson,NOP,PF,23.0,6.0,4.4,1.1,0.8,0.1,.575,.680,2.7
Darius Garland,CLE,PG,20.0,2.8,6.8,1.1,0.1,2.8,.455,.865,2.6
Austin Reaves,LAL,SG,23.6,4.8,6.0,1.1,0.3,2.7,.475,.875,2.7
OG Anunoby,NYK,SF,16.8,5.2,2.2,1.6,0.8,2.4,.475,.815,1.6
Mikal Bridges,NYK,SF,16.4,4.0,3.8,1.1,0.7,2.0,.490,.820,1.4
Nikola Vucevic,CHI,C,17.4,9.6,3.3,0.8,0.7,1.8,.505,.800,1.9
Myles Turner,MIL,C,13.8,5.9,1.6,0.8,1.9,2.0,.455,.780,1.4
Desmond Bane,ORL,SG,20.2,4.5,4.6,1.1,0.4,2.1,.475,.890,2.3
Lauri Markkanen,UTA,PF,26.8,6.8,2.2,1.0,0.6,3.0,.475,.895,1.6
Julius Randle,MIN,PF,22.4,7.0,5.2,1.0,0.3,1.8,.500,.800,2.9
Rudy Gobert,MIN,C,11.0,11.2,1.6,0.8,1.6,0.0,.670,.610,1.4
Norman Powell,MIA,SG,22.8,3.8,2.6,1.2,0.2,2.9,.480,.835,1.8
Brandon Miller,CHA,SF,20.0,4.8,3.4,1.0,0.7,3.1,.430,.875,2.2
Cooper Flagg,DAL,SF,19.0,6.4,3.9,1.2,0.8,1.0,.480,.805,2.2
Coby White,CHI,PG,19.4,3.8,4.8,0.8,0.2,2.8,.445,.880,2.2
Tyler Herro,MIA,SG,21.8,4.8,4.6,0.9,0.2,3.0,.465,.875,2.4
Onyeka Okongwu,ATL,C,15.6,7.8,3.0,1.0,1.1,1.8,.480,.760,1.6
Payton Pritchard,BOS,PG,17.0,4.0,5.2,0.8,0.2,2.8,.465,.860,1.3
Michael Porter Jr.,BKN,SF,24.4,7.2,3.0,1.2,0.3,3.6,.485,.820,2.4
Deni Avdija,POR,SF,25.6,7.0,6.6,0.9,0.5,2.0,.465,.805,3.8
Jalen Duren,DET,C,18.0,10.8,1.9,0.8,0.9,0.0,.640,.750,1.9
Keyonte George,UTA,PG,23.4,3.8,6.6,1.1,0.3,2.8,.455,.895,2.9
Donovan Clingan,POR,C,11.6,11.0,2.0,0.6,1.8,1.0,.515,.700,1.5
VJ Edgecombe,PHI,SG,15.6,5.2,4.2,1.5,0.5,2.2,.435,.810,2.0
Kon Knueppel,CHA,SG,19.2,5.0,3.4,0.7,0.2,3.6,.480,.890,2.0
Stephon Castle,SAS,PG,17.2,5.0,7.2,1.1,0.3,1.2,.465,.735,3.3
Ryan Rollins,MIL,PG,16.8,4.4,5.6,1.6,0.4,2.4,.475,.790,2.7
Matas Buzelis,CHI,PF,15.4,5.6,2.0,0.7,1.5,1.9,.450,.785,1.6
Toumani Camara,POR,SF,13.0,5.6,2.6,1.2,0.6,2.6,.425,.740,1.9
Immanuel Quickley,TOR,PG,16.8,4.0,6.0,1.3,0.2,2.6,.440,.855,1.8
Naz Reid,MIN,PF,14.2,6.2,2.3,0.9,1.0,2.1,.460,.745,1.4
Christian Braun,DEN,SG,12.6,4.8,2.8,1.0,0.3,1.0,.515,.810,1.1
Isaiah Hartenstein,OKC,C,10.4,10.0,3.6,0.9,1.0,0.0,.625,.640,1.6
Nickeil Alexander-Walker,ATL,SG,20.0,3.4,3.7,1.2,0.6,3.2,.460,.895,2.0
Jimmy Butler,GSW,SF,19.8,5.5,4.9,1.4,0.4,1.0,.515,.860,1.6
Paul George,PHI,SF,17.2,5.2,3.8,1.6,0.4,2.4,.425,.825,2.1
Ja Morant,MEM,PG,19.6,3.6,7.8,1.0,0.3,1.1,.425,.830,3.4
Kawhi Leonard,LAC,SF,25.2,6.2,3.6,1.9,0.5,2.4,.490,.890,2.0
Jarrett Allen,CLE,C,13.8,9.2,1.9,0.9,0.9,0.0,.640,.720,1.3
Draymond Green,GSW,PF,8.6,5.8,5.4,1.1,0.8,1.1,.420,.690,2.6
Jrue Holiday,POR,PG,15.8,4.6,6.4,1.0,0.3,2.2,.445,.830,2.4
CJ McCollum,ATL,SG,18.6,3.4,4.0,1.0,0.3,2.6,.450,.780,1.8
Jalen Green,PHX,SG,19.0,4.2,3.6,1.0,0.3,2.7,.425,.800,2.5
Fred VanVleet,HOU,PG,14.4,3.6,5.6,1.5,0.4,2.7,.385,.820,1.6
Andrew Nembhard,IND,PG,17.4,3.0,7.4,1.1,0.2,2.0,.440,.820,2.8
Cam Thomas,BKN,SG,21.0,2.8,3.4,0.6,0.1,2.0,.425,.870,2.4
Mark Williams,PHX,C,12.2,8.2,1.0,0.6,0.9,0.0,.645,.770,1.1
Tari Eason,HOU,PF,11.6,6.4,1.5,1.5,0.7,1.6,.450,.760,1.1
Ausar Thompson,DET,SF,11.4,5.8,3.0,1.9,0.9,0.2,.525,.590,1.6
Kel'el Ware,MIA,C,12.0,9.6,0.9,0.7,1.2,1.2,.530,.700,1.1
Jaden McDaniels,MIN,SF,15.0,4.4,2.7,1.0,0.9,1.5,.510,.830,1.7
Devin Vassell,SAS,SG,14.8,4.0,2.6,1.1,0.4,2.4,.445,.820,1.2
Shaedon Sharpe,POR,SG,21.6,4.6,2.8,1.3,0.3,2.3,.450,.800,2.3
Zach LaVine,SAC,SG,20.4,3.0,2.6,0.8,0.3,2.9,.470,.870,1.9
DeMar DeRozan,SAC,SF,18.8,3.0,4.0,1.0,0.3,0.9,.490,.865,1.6
Jakob Poeltl,TOR,C,11.0,8.0,2.2,0.9,1.0,0.0,.650,.570,1.4
Dillon Brooks,PHX,SF,20.6,3.6,1.8,1.0,0.2,2.4,.440,.840,1.9
Reed Sheppard,HOU,PG,13.2,3.0,3.8,1.5,0.6,2.5,.440,.800,1.5
Jeremiah Fears,NOP,PG,14.6,3.6,3.4,1.2,0.3,1.3,.435,.790,2.4
Ace Bailey,UTA,SF,13.0,4.2,1.8,0.7,0.8,1.6,.450,.780,1.5
Santi Aldama,MEM,PF,14.0,6.8,3.0,0.8,0.7,1.9,.455,.750,1.3
Wendell Carter Jr.,ORL,C,11.8,7.6,2.0,0.8,0.6,1.2,.505,.780,1.2
"""
KEYS = ['pts', 'reb', 'ast', 'stl', 'blk', 'tpm', 'fg_pct', 'ft_pct', 'to']
POOL = []
for line in RAW.strip().splitlines():
    f = line.split(',')
    p = dict(name=f[0], team=f[1], position=f[2], games=rng.randint(62, 78),
             mpg=round(rng.uniform(27, 36), 1), **{k: float(v) for k, v in zip(KEYS, f[3:])})
    POOL.append(p)

# z-scores (turnovers negated: fewer is better)
mean = {k: st.mean(p[k] for p in POOL) for k in KEYS}
sd = {k: st.pstdev(p[k] for p in POOL) for k in KEYS}
for p in POOL:
    p['z_scores'] = {c: round((p[k] - mean[k]) / sd[k] * (-1 if c == 'TO' else 1), 2) for c, k in zip(CATS, KEYS)}
    p['total_value'] = round(sum(p['z_scores'].values()), 2)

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

db_data = {}
for lid, lname, mine, record, slot, names in LEAGUES:
    # noisy snake draft, 8 teams x 10 rounds; my team drafts from `slot`
    order = names[1:]
    order.insert(slot - 1, mine)
    avail = sorted(POOL, key=lambda p: -p['total_value'])
    rosters = {n: [] for n in names}
    picks = []
    for rnd in range(1, 11):
        for team in (order if rnd % 2 else order[::-1]):
            p = avail.pop(rng.randrange(1 if team == mine else 5))
            rosters[team].append(p)
            picks.append(dict(pick_number=len(picks) + 1, round=rnd, player_name=p['name'],
                              team_name=team, is_my_pick=team == mine))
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

    free = [p['name'] for p in avail]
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

DEMO_LEAGUES = db_data
BLOCKED = {'auth_google', 'auth_google_callback', 'auth_yahoo', 'callback', 'sync_leagues',
           'sync_process', 'upload_projections', 'settings', 'logout', 'admin_bypass',
           'api_leagues', 'api_projections'}


def _seed():
    db.create_all()
    if User.query.filter_by(google_id='demo').first():
        return
    user = User(google_id='demo', email='demo@example.com', name='Demo',
                yahoo_connected=True, last_sync=datetime.utcnow())
    db.session.add(user)
    db.session.flush()
    for data in DEMO_LEAGUES.values():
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
    with app.app_context():
        _seed()

    @app.before_request
    def demo_guard():
        if request.endpoint in BLOCKED:
            return redirect(url_for('index'))
        if request.endpoint != 'static' and not current_user.is_authenticated:
            login_user(User.query.filter_by(google_id='demo').one())

    app.view_functions['api_draft_results'] = _draft_results
