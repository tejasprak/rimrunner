"""Read-only Yahoo Fantasy basketball client.

No files and no shared cache: every call takes the signed-in user's own token,
so one person's data can never be served to another.
"""
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta

import requests

API = 'https://fantasysports.yahooapis.com/fantasy/v2/'
TOKEN_URL = 'https://api.login.yahoo.com/oauth2/get_token'
STAT_IDS = {'5': 'FG%', '8': 'FT%', '10': '3PM', '12': 'PTS', '15': 'REB',
            '16': 'AST', '17': 'STL', '18': 'BLK', '19': 'TO'}


class YahooError(Exception):
    """A message that is safe to show the person."""


def fetch(path, token):
    """GET a Fantasy API resource and return its XML root, namespaces removed."""
    try:
        response = requests.get(API + path, headers={'Authorization': f'Bearer {token}'}, timeout=30)
    except requests.RequestException:
        raise YahooError('Could not reach Yahoo. Try again in a minute.')
    if not response.ok:
        # Yahoo's own words, for the server log; the response holds no tokens
        print(f'Yahoo {response.status_code} for {path}: {" ".join(response.text.split())[:400]}', flush=True)
    if response.status_code in (401, 403):
        raise YahooError('Yahoo refused access to your fantasy data. '
                         'This app may still be waiting for Yahoo to approve it.')
    if not response.ok:
        raise YahooError(f'Yahoo returned an error ({response.status_code}). Try again later.')
    # the root tag carries namespaces and prefixed attributes; a bare one is easier to search
    body = re.sub(r'<fantasy_content[^>]*>', '<fantasy_content>', response.text, count=1)
    try:
        return ET.fromstring(body.encode('utf-8'))
    except ET.ParseError:
        raise YahooError('Yahoo sent something unreadable. Try again later.')


def access_token(user, client_id, client_secret):
    """The user's access token, refreshed first if it has run out."""
    if user.yahoo_token_expires and user.yahoo_token_expires > datetime.utcnow() + timedelta(minutes=2):
        return user.yahoo_access_token
    try:
        response = requests.post(TOKEN_URL, timeout=30, data={
            'grant_type': 'refresh_token', 'refresh_token': user.yahoo_refresh_token,
            'client_id': client_id, 'client_secret': client_secret})
    except requests.RequestException:
        raise YahooError('Could not reach Yahoo. Try again in a minute.')
    if not response.ok:
        raise YahooError('Your Yahoo sign-in has expired. Sign in with Yahoo again.')
    body = response.json()
    user.yahoo_access_token = body['access_token']
    user.yahoo_refresh_token = body.get('refresh_token') or user.yahoo_refresh_token
    user.yahoo_token_expires = datetime.utcnow() + timedelta(seconds=int(body.get('expires_in', 3600)))
    return user.yahoo_access_token


def text(node, path, default=''):
    found = node.find(path)
    return found.text if found is not None and found.text is not None else default


def number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def account_id(token):
    guid = text(fetch('users;use_login=1', token), './/user/guid')
    if not re.fullmatch(r'[A-Za-z0-9]{6,64}', guid):
        raise YahooError('Yahoo did not say which account signed in.')
    return guid


def leagues(token):
    """This season's NBA leagues."""
    root = fetch('users;use_login=1/games;game_keys=nba/leagues', token)
    return [dict(key=text(lg, 'league_key'), name=text(lg, 'name'), week=text(lg, 'current_week', '1'))
            for lg in root.iter('league')]


def league(token, key):
    """Everything the dashboard needs for one league."""
    teams = []
    for t in fetch(f'league/{key}/teams', token).iter('team'):
        teams.append(dict(key=text(t, 'team_key'), name=text(t, 'name'),
                          manager=text(t, './/manager/nickname', 'Manager'),
                          mine=text(t, 'is_owned_by_current_login') == '1'))

    records = {}
    for t in fetch(f'league/{key}/standings', token).iter('team'):
        totals = './/team_standings/outcome_totals/'
        records[text(t, 'team_key')] = tuple(int(number(text(t, totals + k)) or 0)
                                            for k in ('wins', 'losses', 'ties'))

    for team in teams:
        team['record'] = records.get(team['key'], (0, 0, 0))
        team['players'] = [
            dict(name=text(p, 'name/full'),
                 positions=','.join(x.text for x in p.findall('eligible_positions/position') if x.text),
                 slot=text(p, 'selected_position/position'))
            for p in fetch(f"team/{team['key']}/roster/players", token).iter('player')]

    board = fetch(f'league/{key}/scoreboard', token)
    matchups = []
    for m in board.iter('matchup'):
        sides = {}
        for t in m.iter('team'):
            stats = {}
            for s in t.findall('team_stats/stats/stat'):
                category = STAT_IDS.get(text(s, 'stat_id'))
                if category:
                    stats[category] = number(text(s, 'value'))
            sides[text(t, 'team_key')] = stats
        if len(sides) == 2:
            matchups.append(sides)

    transactions = []
    for t in fetch(f'league/{key}/transactions', token).iter('transaction'):
        players = []
        team_names = []
        for p in t.iter('player'):
            players.append(dict(name=text(p, 'name/full'),
                                transaction_type=text(p, 'transaction_data/type', text(t, 'type'))))
            team_names += [n for n in (text(p, 'transaction_data/destination_team_name'),
                                       text(p, 'transaction_data/source_team_name')) if n]
        if players:
            stamp = number(text(t, 'timestamp'))
            transactions.append(dict(
                type=text(t, 'type').title(), players=players, teams=team_names,
                timestamp=datetime.utcfromtimestamp(stamp).strftime('%b %d') if stamp else ''))
        if len(transactions) == 20:
            break

    picks = []
    for team in teams:
        try:
            root = fetch(f"team/{team['key']}/draftresults;out=players", token)
        except YahooError:
            continue  # draft history is a nicety; the rest still works
        for d in root.iter('draft_result'):
            name = text(d, './/name/full')
            if name:
                picks.append(dict(pick_number=int(number(text(d, 'pick')) or 0),
                                  round=int(number(text(d, 'round')) or 0), player_name=name,
                                  team_name=team['name'], is_my_pick=team['mine']))

    return dict(teams=teams, matchups=matchups, week=text(board, './/scoreboard/week', ''),
                transactions=transactions, picks=sorted(picks, key=lambda p: p['pick_number']))
