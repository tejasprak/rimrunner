"""Turn rosters into the dashboard: team values, this week's matchup, add/drop ideas.

Used for both the sample leagues and real Yahoo leagues.
"""
import statistics as st

from player_matching import normalize_name

CATS = ['PTS', 'REB', 'AST', 'STL', 'BLK', '3PM', 'FG%', 'FT%', 'TO']
KEYS = ['pts', 'reb', 'ast', 'stl', 'blk', 'tpm', 'fg_pct', 'ft_pct', 'to']
# No NBA schedule is loaded, so a "week" is a typical one
GAMES_PER_WEEK = 3.4
INJURED_SLOTS = {'IL', 'IL+', 'INJ'}
# Spellings Yahoo uses that differ from the box scores
ALIASES = {'nicolas claxton': 'nic claxton', 'alex sarr': 'alexandre sarr',
           'cam johnson': 'cameron johnson', 'herb jones': 'herbert jones'}


def name_key(name):
    key = normalize_name(name).replace('.', '')
    return ALIASES.get(key, key)


def totals(roster):
    """Per-game totals for a set of players; percentages weighted by attempts."""
    out = {c: sum(p[k] for p in roster) for c, k in zip(CATS, KEYS)}
    for cat, key, attempts, per_point in (('FG%', 'fg_pct', 'fga', 0.78), ('FT%', 'ft_pct', 'fta', 0.24)):
        volume = [p.get(attempts, p['pts'] * per_point) for p in roster]
        out[cat] = sum(p[key] * v for p, v in zip(roster, volume)) / sum(volume) if sum(volume) else 0
    return out


def week_totals(roster):
    """Projected category totals for one week, leaving out injured players."""
    active = [p for p in roster if not p.get('injured') and p.get('status') != 'Out']
    return {c: v if c.endswith('%') else v * GAMES_PER_WEEK for c, v in totals(active).items()}


def matchup_score(a, b):
    """Each category is one point, split by how far ahead you are."""
    cats = {}
    for c in CATS:
        x, y = a[c], b[c]
        if c == 'TO':
            x, y = y, x
        total = abs(x) + abs(y)
        cats[c] = 0.5 if x == y or not total else 0.5 + 0.5 * (x - y) / total
    return cats


def ahead(mine, theirs, cat):
    return mine[cat] < theirs[cat] if cat == 'TO' else mine[cat] > theirs[cat]


def show(cat, value):
    if value is None:
        return None
    return round(value, 3) if cat.endswith('%') else round(value)


def suggest(roster, opponent, free_agents, count=5):
    """Add/drop pairs that raise rest-of-season value, with what changes this week."""
    adds = sorted((p for p in free_agents if p.get('status') != 'Out' and p.get('games', 1) > 0),
                  key=lambda p: -p['total_value'])[:30]
    drops = sorted((p for p in roster if not p.get('injured')), key=lambda p: p['total_value'])[:6]
    before = week_totals(roster)
    their = week_totals(opponent) if opponent else None

    ideas = []
    for add in adds:
        for drop in drops:
            gain = add['total_value'] - drop['total_value']
            if gain < 0.5:
                continue
            after = week_totals([p for p in roster if p is not drop] + [add])
            wins = [c for c in CATS if their and ahead(after, their, c) and not ahead(before, their, c)]
            losses = [c for c in CATS if their and ahead(before, their, c) and not ahead(after, their, c)]
            changes = []
            for c in CATS:
                delta = after[c] - before[c]
                delta = round(delta, 3) if c.endswith('%') else round(delta, 1)
                if abs(delta) >= (0.002 if c.endswith('%') else 0.5):
                    changes.append(dict(cat=c, delta=delta, good=(delta < 0) if c == 'TO' else delta > 0))
            brief = lambda p: dict(name=p['name'], team=p.get('team', ''), status=p.get('status', ''),
                                   value=round(p['total_value'], 2))
            ideas.append(dict(add=brief(add), drop=brief(drop), gain=round(gain, 2), changes=changes,
                              wins=wins, losses=losses, rank=gain + len(wins) - len(losses)))

    # each player appears in one idea only
    used, out = set(), []
    for idea in sorted(ideas, key=lambda i: -i['rank']):
        pair = {idea['add']['name'], idea['drop']['name']}
        if not pair & used:
            used |= pair
            out.append(idea)
        if len(out) == count:
            break
    return out


def view(lid, name, mine, teams, opponent, week, actual, transactions, picks, free_agents, unmatched=()):
    """Build what the dashboard stores for one league.

    teams: {team name: dict(manager, record=(w, l, t), players=[pool rows])}
    actual: {team name: {category: value so far}}
    """
    tot = {n: totals(t['players']) for n, t in teams.items()}
    mean = {c: st.mean(t[c] for t in tot.values()) for c in CATS}
    spread = {c: st.pstdev(t[c] for t in tot.values()) or 1 for c in CATS}
    rows = []
    for n, team in teams.items():
        z = {c: round((tot[n][c] - mean[c]) / spread[c] * (-1 if c == 'TO' else 1), 2) for c in CATS}
        share = [st.mean(1 if v > 0.5 else 0 for v in matchup_score(tot[n], tot[o]).values())
                 for o in teams if o != n]
        pct = round(st.mean(share), 3) if share else 0.5
        w, l, t = team['record']
        rows.append(dict(team_name=n, manager=team['manager'], wins=w, losses=l, ties=t,
                         win_pct=pct, projected_win_pct=pct, z_scores=z))
    rows.sort(key=lambda r: -r['win_pct'])
    standings = [dict(rank=i + 1, **{k: r[k] for k in ('team_name', 'manager', 'wins', 'losses', 'ties')})
                 for i, r in enumerate(sorted(rows, key=lambda r: (-r['wins'], -r['win_pct'])))]

    roster = teams[mine]['players']
    if opponent in teams:
        mp, op = week_totals(roster), week_totals(teams[opponent]['players'])
        score = matchup_score(mp, op)
        so_far = actual.get(mine, {}), actual.get(opponent, {})
        categories = [dict(category=c, my_score=round(score[c], 2), opp_score=round(1 - score[c], 2),
                           my_actual=show(c, so_far[0].get(c)), my_projected=show(c, mp[c]),
                           opp_actual=show(c, so_far[1].get(c)), opp_projected=show(c, op[c]))
                      for c in CATS]
        total = round(sum(score.values()), 2)
        matchup = dict(week=week, has_live_stats=True, scored_on='projected', categories=categories,
                       my_team=dict(name=mine, manager=teams[mine]['manager']),
                       opponent=dict(name=opponent, manager=teams[opponent]['manager']),
                       total_score=dict(my_score=total, opp_score=round(len(CATS) - total, 2)))
    else:
        matchup = dict(error='Yahoo has no matchup for your team this week.')

    record = '-'.join(str(x) for x in teams[mine]['record'])
    rank = [r['team_name'] for r in rows].index(mine) + 1
    extras = dict(
        suggestions=suggest(roster, teams[opponent]['players'] if opponent in teams else None, free_agents),
        draft=dict(league_id=lid, league_name=name, draft_results=picks),
        unmatched=list(unmatched))
    return dict(
        card=dict(league_id=lid, league_name=name, my_team_name=mine, my_team_record=record,
                  projected_rank=rank, projected_win_pct=rows[rank - 1]['win_pct']),
        detail=dict(standings=standings, transactions=transactions, current_matchup=matchup, team_z_scores=rows,
                    my_team_analysis=dict(players=sorted(roster, key=lambda p: -p['total_value']))),
        extras=extras)
