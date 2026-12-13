"""Accounts are Yahoo sign-ins: no passwords, and each person sees only their own leagues."""
import json
from datetime import datetime, timedelta

from flask import current_app, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_user
from requests_oauthlib import OAuth2Session

import league
import yahoo_client as yahoo
from models import db, User, League

# Pages from the old single-owner app that have no place here
BLOCKED = {'auth_google', 'auth_google_callback', 'upload_projections', 'settings', 'logout',
           'admin_bypass', 'api_leagues', 'api_projections'}
RESYNC_AFTER = timedelta(seconds=60)


def yahoo_ready():
    return bool(current_app.config.get('YAHOO_READY'))


def signed_in():
    return current_user.is_authenticated and current_user.google_id.startswith('yahoo-')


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


def save_leagues(user, leagues):
    League.query.filter_by(user_id=user.id).delete()
    for data in leagues.values():
        card, detail = data['card'], clean_names(data['detail'])
        db.session.add(League(
            user_id=user.id,
            league_id=card['league_id'],
            league_name=clean_names(card['league_name']),
            my_team_name=clean_names(card['my_team_name']),
            my_team_record=card['my_team_record'],
            # the app reads records from the standings column and rankings from team_projections
            standings=json.dumps([{**t, **{k: r[k] for k in ('wins', 'losses', 'ties')}}
                                  for t in detail['team_z_scores'] for r in detail['standings']
                                  if r['team_name'] == t['team_name']]),
            team_projections=json.dumps(detail['team_z_scores']),
            roster=json.dumps(detail['my_team_analysis']['players']),
            transactions=json.dumps(detail['transactions']),
            matchup=json.dumps(detail['current_matchup']),
            free_agents=json.dumps(clean_names(data['extras'])),
        ))
    db.session.commit()


def build_real(info, raw, pool):
    """One Yahoo league in the dashboard's shape."""
    by_key = {league.name_key(p['name']): p for p in pool}
    teams, unmatched, rostered = {}, [], set()
    mine = None
    actual_keys = {}
    for team in raw['teams']:
        name = team['name']
        while name in teams:
            name += ' (2)'
        players = []
        for p in team['players']:
            key = league.name_key(p['name'])
            rostered.add(key)
            if key in by_key:
                players.append({**by_key[key], 'name': p['name'], 'position': p['positions'],
                                'injured': p['slot'] in league.INJURED_SLOTS})
            elif team['mine']:
                unmatched.append(p['name'])
        teams[name] = dict(manager=team['manager'], record=team['record'], players=players)
        actual_keys[team['key']] = name
        if team['mine']:
            mine = name
    if not mine or not teams[mine]['players']:
        return None  # nothing to score yet, for instance before the draft

    opponent, actual = None, {}
    for sides in raw['matchups']:
        if any(actual_keys.get(k) == mine for k in sides):
            actual = {actual_keys[k]: stats for k, stats in sides.items() if k in actual_keys}
            opponent = next((n for n in actual if n != mine), None)
    transactions = [dict(type=t['type'], timestamp=t['timestamp'], players=t['players'],
                         team=(t['teams'] or [''])[0], is_my_team=mine in t['teams'])
                    for t in raw['transactions']]
    # a rostered player we could not match must never be offered as a free agent
    unknown = {k.split()[-1] for k in rostered - set(by_key)}
    free = [p for k, p in ((league.name_key(p['name']), p) for p in pool)
            if k not in rostered and k.split()[-1] not in unknown]
    return league.view(info['key'], info['name'], mine, teams, opponent, raw['week'] or info['week'],
                       actual, transactions, raw['picks'], free, unmatched)


def init_accounts(app, projection_pool):
    client_id = app.config['YAHOO_CLIENT_ID']
    client_secret = app.config['YAHOO_CLIENT_SECRET']

    def home():
        return redirect(url_for('index'))

    def signin():
        if not yahoo_ready():
            flash('Yahoo sign-in is not switched on for this site yet.', 'error')
            return home()
        # the sign-in cookie has to live on the host Yahoo sends people back to
        back = app.config['YAHOO_REDIRECT_URI']
        host = back.split('//', 1)[-1].split('/', 1)[0]
        if host != request.host:
            return redirect(back.rsplit('/', 1)[0] + '/')
        return redirect(url_for('auth_yahoo'))

    def callback():
        state = session.pop('oauth_state', None)
        if not state or request.args.get('state') != state or not request.args.get('code'):
            flash('Yahoo sign-in did not finish. Try again.', 'error')
            return home()
        try:
            token = OAuth2Session(client_id, state=state, redirect_uri=app.config['YAHOO_REDIRECT_URI']).fetch_token(
                yahoo.TOKEN_URL, code=request.args['code'], client_secret=client_secret)
        except Exception as e:
            print(f'Yahoo token exchange failed: {type(e).__name__}')
            flash('Yahoo sign-in did not finish. Try again.', 'error')
            return home()
        try:
            google_id = 'yahoo-' + yahoo.account_id(token['access_token'])
        except yahoo.YahooError as e:
            flash(str(e), 'error')
            return home()

        # the column is named for the old Google sign-in; it holds the account key
        user = User.query.filter_by(google_id=google_id).first()
        if not user:
            user = User(google_id=google_id, email=f'{google_id}@example.com', yahoo_connected=True)
            db.session.add(user)
        user.yahoo_access_token = token['access_token']
        user.yahoo_refresh_token = token.get('refresh_token')
        user.yahoo_token_expires = datetime.utcnow() + timedelta(seconds=int(token.get('expires_in', 3600)))
        user.last_login = datetime.utcnow()
        db.session.commit()
        session.clear()
        session.permanent = True
        session['account'] = google_id
        login_user(user)
        return redirect(url_for('sync_leagues'))

    def sync():
        if not signed_in():
            return home()
        if current_user.last_sync and datetime.utcnow() - current_user.last_sync < RESYNC_AFTER:
            flash('Synced less than a minute ago.', 'success')
            return home()
        try:
            token = yahoo.access_token(current_user, client_id, client_secret)
            db.session.commit()
            pool = projection_pool()
            found = yahoo.leagues(token)
            built, skipped = {}, []
            for info in found:
                try:
                    data = build_real(info, yahoo.league(token, info['key']), pool)
                except Exception as e:
                    print(f"Could not read league {info['key']}: {type(e).__name__}: {e}")
                    data = None
                if data:
                    built[info['key']] = data
                else:
                    skipped.append(info['name'])
        except yahoo.YahooError as e:
            flash(str(e), 'error')
            return home()
        if found and not built:
            flash('Could not load your leagues from Yahoo. A league needs a drafted team. '
                  'Anything synced before is unchanged.', 'error')
            return home()
        save_leagues(current_user, built)
        current_user.last_sync = datetime.utcnow()
        db.session.commit()
        if skipped:
            flash('Could not load: ' + clean_names(', '.join(skipped)) + '. A league needs a drafted team.', 'error')
        if built:
            flash(f"Synced {len(built)} league{'s' if len(built) != 1 else ''}.", 'success')
        else:
            flash('This Yahoo account has no NBA leagues this season.', 'error')
        return home()

    def account():
        if not signed_in():
            return home()
        count = League.query.filter_by(user_id=current_user.id).count()
        return render_template('account.html', league_count=count)

    def sign_out():
        session.clear()
        login_user(User.query.filter_by(google_id='demo').one())
        flash('Signed out.', 'success')
        return home()

    def delete_account():
        if signed_in():
            user = User.query.get(current_user.id)
            session.clear()
            login_user(User.query.filter_by(google_id='demo').one())
            db.session.delete(user)
            db.session.commit()
            flash('Your account and everything read from Yahoo were deleted.', 'success')
        return home()

    app.add_url_rule('/signin', 'signin', signin, methods=['POST'])
    app.add_url_rule('/signout', 'signout', sign_out, methods=['POST'])
    app.add_url_rule('/account', 'account', account)
    app.add_url_rule('/account/delete', 'delete_account', delete_account, methods=['POST'])
    app.add_url_rule('/privacy', 'privacy', lambda: render_template('privacy.html'))
    app.view_functions['callback'] = callback
    app.view_functions['sync_process'] = sync
    app.context_processor(lambda: {'yahoo_ready': yahoo_ready(), 'signed_in': signed_in()})

    @app.before_request
    def guard():
        if request.endpoint in BLOCKED:
            return home()
        if request.endpoint in ('auth_yahoo', 'callback') and not yahoo_ready():
            return home()
        if request.endpoint == 'static':
            return
        # a session may only be the shared sample account or the Yahoo account it signed in as;
        # row ids get reused after a deletion, so the id alone is not enough
        if current_user.is_authenticated and current_user.google_id in ('demo', session.get('account')):
            return
        session.pop('account', None)
        login_user(User.query.filter_by(google_id='demo').one())
