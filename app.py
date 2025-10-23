"""
Fantasy Basketball Dashboard
Main Flask application
"""
from flask import Flask, render_template, jsonify, request, session, redirect, url_for
from data_loader import load_projections, get_yahoo_leagues
from analytics import calculate_player_value, simulate_matchup
import os
import json
from requests_oauthlib import OAuth2Session

app = Flask(__name__)
app.secret_key = os.urandom(24)  # For session management

# Yahoo OAuth Configuration
YAHOO_CLIENT_ID = os.getenv('YAHOO_CLIENT_ID', '')
YAHOO_CLIENT_SECRET = os.getenv('YAHOO_CLIENT_SECRET', '')
YAHOO_REDIRECT_URI = os.getenv('YAHOO_REDIRECT_URI', 'https://localhost:8000/callback')

AUTHORIZATION_BASE_URL = 'https://api.login.yahoo.com/oauth2/request_auth'
TOKEN_URL = 'https://api.login.yahoo.com/oauth2/get_token'

# Load credentials from .env file if exists
def load_yahoo_credentials():
    try:
        # Try loading from .env file
        if os.path.exists('.env'):
            with open('.env', 'r') as f:
                for line in f:
                    line = line.strip()
                    if line.startswith('YAHOO_CLIENT_ID='):
                        client_id = line.split('=', 1)[1].strip()
                        if client_id:
                            return client_id, os.getenv('YAHOO_CLIENT_SECRET', '')
                    elif line.startswith('YAHOO_CLIENT_SECRET='):
                        client_secret = line.split('=', 1)[1].strip()
                        if client_secret and YAHOO_CLIENT_ID:
                            return YAHOO_CLIENT_ID, client_secret
        # Try loading from config.json
        if os.path.exists('config.json'):
            with open('config.json', 'r') as f:
                config = json.load(f)
                return config.get('client_id', ''), config.get('client_secret', '')
    except Exception as e:
        print(f"Error loading credentials: {e}")
    return '', ''

# Try to load from file if env vars not set
if not YAHOO_CLIENT_ID or not YAHOO_CLIENT_SECRET:
    YAHOO_CLIENT_ID, YAHOO_CLIENT_SECRET = load_yahoo_credentials()

# Cache for data
_leagues_cache = None
_projections_cache = None

def get_leagues():
    """Get leagues for current user (no caching for multi-user)."""
    persist_key = get_user_persist_key()
    return get_yahoo_leagues(persist_key)

def get_projections():
    """Get projections with caching."""
    global _projections_cache
    if _projections_cache is None:
        _projections_cache = load_projections()
    return _projections_cache

@app.route('/')
def index():
    """Main dashboard page."""
    # Check if user is authenticated
    if 'oauth_token' not in session:
        return redirect(url_for('login'))
    
    # Ensure session ID exists
    get_user_persist_key()
    
    try:
        leagues = get_leagues()
        return render_template('index.html', leagues=leagues)
    except Exception as e:
        # If there's an auth error, redirect to login
        print(f"Error loading leagues: {e}")
        import traceback
        traceback.print_exc()
        session.clear()
        return redirect(url_for('login'))

@app.route('/login')
def login():
    """Login page - show sign in button."""
    if not YAHOO_CLIENT_ID or not YAHOO_CLIENT_SECRET:
        return render_template('setup.html')
    
    # Show login page with "Sign in with Yahoo" button
    return render_template('login.html')

@app.route('/auth/yahoo')
def auth_yahoo():
    """Initiate Yahoo OAuth flow."""
    if not YAHOO_CLIENT_ID or not YAHOO_CLIENT_SECRET:
        return redirect(url_for('login'))
    
    yahoo = OAuth2Session(YAHOO_CLIENT_ID, redirect_uri=YAHOO_REDIRECT_URI)
    authorization_url, state = yahoo.authorization_url(AUTHORIZATION_BASE_URL)
    
    # State is used to prevent CSRF, keep this for later
    session['oauth_state'] = state
    return redirect(authorization_url)

@app.route('/callback')
def callback():
    """OAuth callback handler."""
    try:
        yahoo = OAuth2Session(
            YAHOO_CLIENT_ID,
            state=session.get('oauth_state'),
            redirect_uri=YAHOO_REDIRECT_URI
        )
        
        token = yahoo.fetch_token(
            TOKEN_URL,
            client_secret=YAHOO_CLIENT_SECRET,
            authorization_response=request.url
        )
        
        # Store token in session
        session['oauth_token'] = token
        
        # Save to yahoofantasy format for this user
        save_token_to_yahoofantasy(token)
        
        # Show loading page before redirecting to dashboard
        return render_template('loading.html')
    except Exception as e:
        print(f"OAuth callback error: {e}")
        import traceback
        traceback.print_exc()
        return f"Authentication failed: {str(e)}", 400

@app.route('/logout')
def logout():
    """Clear session and logout."""
    session.clear()
    return redirect(url_for('login'))

def get_user_persist_key():
    """Get unique persist key for current user session."""
    import os
    
    # Create sessions directory if it doesn't exist
    sessions_dir = 'sessions'
    if not os.path.exists(sessions_dir):
        os.makedirs(sessions_dir)
    
    if 'session_id' not in session:
        import uuid
        session['session_id'] = str(uuid.uuid4())
    
    # Return path with sessions/ prefix
    return os.path.join(sessions_dir, session['session_id'])

def save_token_to_yahoofantasy(token):
    """Save token in yahoofantasy library format for this user."""
    try:
        from yahoofantasy.util.persistence import save
        from time import time
        
        persist_key = get_user_persist_key()
        
        save(
            "auth",
            {
                "client_id": YAHOO_CLIENT_ID,
                "client_secret": YAHOO_CLIENT_SECRET,
                "access_token": token.get('access_token'),
                "access_token_expires": time() + token.get('expires_in', 3600),
                "refresh_token": token.get('refresh_token')
            },
            persist_key=persist_key,
            overwrite=True
        )
        print(f"✅ Saved auth for user session: {persist_key}")
    except Exception as e:
        print(f"Error saving token: {e}")
        import traceback
        traceback.print_exc()

@app.route('/portfolio')
def portfolio():
    """Portfolio analysis page."""
    return render_template('portfolio.html')

@app.route('/draft')
def draft():
    """Draft analysis page."""
    return render_template('draft.html')

@app.route('/api/leagues')
def api_leagues():
    """Get all leagues."""
    leagues = get_leagues()
    return jsonify(leagues)

@app.route('/api/league/<league_id>')
def api_league_detail(league_id):
    """Get detailed league info."""
    from yahoo_api import get_league_standings, get_league_transactions, get_current_matchup, get_free_agents, get_team_z_scores, get_my_team_analysis
    
    try:
        projections = get_projections()
        standings = get_league_standings(league_id)
        persist_key = get_user_persist_key()
        transactions = get_league_transactions(league_id, limit=None, persist_key=persist_key)
        matchup = get_current_matchup(league_id, projections)
        free_agents = get_free_agents(league_id, projections, limit=50)
        team_z_scores = get_team_z_scores(league_id, projections)
        my_team_analysis = get_my_team_analysis(league_id, projections)
        
        return jsonify({
            'league_id': league_id,
            'standings': standings,
            'transactions': transactions,
            'current_matchup': matchup,
            'free_agents': free_agents,
            'team_z_scores': team_z_scores,
            'my_team_analysis': my_team_analysis
        })
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

@app.route('/api/projections')
def api_projections():
    """Get player projections."""
    projections = get_projections()
    return jsonify(projections.to_dict('records'))

@app.route('/api/portfolio')
def api_portfolio():
    """Get portfolio analysis - players owned across multiple leagues."""
    from yahoofantasy import Context, League
    from collections import defaultdict
    
    try:
        # Get hidden leagues from query parameter
        hidden_leagues_param = request.args.get('hidden_leagues', '')
        hidden_leagues = hidden_leagues_param.split(',') if hidden_leagues_param else []
        
        leagues = get_leagues()
        projections = get_projections()
        
        # Track player ownership across leagues
        player_ownership = defaultdict(lambda: {
            'leagues': [],
            'total_leagues': 0,
            'player_name': '',
            'stats': {}
        })
        
        ctx = Context()
        
        for league in leagues:
            if league.get('error'):
                continue
            
            # Skip hidden leagues
            if league['league_id'] in hidden_leagues:
                continue
                
            try:
                league_obj = League(ctx, league['league_id'])
                
                # Find user's team
                my_team = None
                for team in league_obj.teams():
                    if hasattr(team, 'is_owned_by_current_login') and team.is_owned_by_current_login:
                        my_team = team
                        break
                
                if not my_team:
                    continue
                
                # Get roster
                for player in my_team.players():
                    if not hasattr(player, 'name') or not hasattr(player.name, 'full'):
                        continue
                    
                    player_name = player.name.full
                    player_key = player_name.lower()
                    
                    player_ownership[player_key]['player_name'] = player_name
                    player_ownership[player_key]['total_leagues'] += 1
                    player_ownership[player_key]['leagues'].append({
                        'league_id': league['league_id'],
                        'league_name': league['league_name'],
                        'team_name': league.get('my_team', {}).get('team_name', 'Unknown')
                    })
                    
                    # Try to get stats from projections
                    if player_ownership[player_key]['stats'] == {}:
                        from player_matching import normalize_name
                        normalized = normalize_name(player_name)
                        proj_match = projections[projections['Name'].apply(normalize_name) == normalized]
                        if len(proj_match) > 0:
                            proj = proj_match.iloc[0]
                            
                            # Calculate total value from z-scores
                            z_cols = ['PTS_z', 'REB_z', 'AST_z', 'STL_z', 'BLK_z', '3PM_z', 'FG%_z', 'FT%_z', 'TO_z']
                            total_value = 0
                            for col in z_cols:
                                if col in proj:
                                    total_value += float(proj[col])
                            
                            player_ownership[player_key]['stats'] = {
                                'ppg': round(proj.get('p/g', 0), 1),
                                'rpg': round(proj.get('r/g', 0), 1),
                                'apg': round(proj.get('a/g', 0), 1),
                                'total_value': round(total_value, 2)
                            }
            
            except Exception as e:
                print(f"Error processing league {league.get('league_id')}: {e}")
                continue
        
        # Convert to list and sort by ownership count
        portfolio = []
        for player_key, data in player_ownership.items():
            portfolio.append({
                'player_name': data['player_name'],
                'ownership_count': data['total_leagues'],
                'leagues': data['leagues'],
                'stats': data['stats']
            })
        
        # Sort by ownership count (descending), then by total value
        portfolio.sort(key=lambda x: (
            -x['ownership_count'],
            -x['stats'].get('total_value', 0)
        ))
        
        return jsonify({
            'portfolio': portfolio,
            'total_players': len(portfolio),
            'total_leagues': len([l for l in leagues if not l.get('error')])
        })
        
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

@app.route('/api/draft-results')
def api_draft_results():
    """Get draft results for all leagues."""
    from yahoofantasy import Context, League
    from collections import defaultdict
    
    try:
        # Get hidden leagues from query parameter
        hidden_leagues_param = request.args.get('hidden_leagues', '')
        hidden_leagues = hidden_leagues_param.split(',') if hidden_leagues_param else []
        
        leagues = get_leagues()
        projections = get_projections()
        ctx = Context()
        
        draft_data = []
        player_draft_info = defaultdict(list)  # Track where each player was drafted
        
        for league in leagues:
            if league.get('error'):
                continue
            
            # Skip hidden leagues
            if league['league_id'] in hidden_leagues:
                continue
            
            try:
                league_obj = League(ctx, league['league_id'])
                
                # Get draft results
                draft_results = []
                try:
                    if hasattr(league_obj, 'draft_results'):
                        for pick in league_obj.draft_results():
                            # Handle encoding issues with player names
                            try:
                                player_name = pick.player.name.full if hasattr(pick.player, 'name') else 'Unknown'
                                # Ensure proper encoding
                                if isinstance(player_name, bytes):
                                    player_name = player_name.decode('utf-8', errors='replace')
                                elif isinstance(player_name, str):
                                    # Re-encode to handle any encoding issues
                                    player_name = player_name.encode('utf-8', errors='replace').decode('utf-8')
                            except Exception as e:
                                print(f"Error decoding player name: {e}")
                                player_name = 'Unknown'
                            
                            try:
                                team_name = pick.team.name if hasattr(pick, 'team') and hasattr(pick.team, 'name') else 'Unknown'
                                if isinstance(team_name, bytes):
                                    team_name = team_name.decode('utf-8', errors='replace')
                            except:
                                team_name = 'Unknown'
                            
                            # Check if this is user's pick
                            is_my_pick = False
                            if hasattr(pick, 'team') and hasattr(pick.team, 'is_owned_by_current_login'):
                                is_my_pick = pick.team.is_owned_by_current_login
                            
                            pick_data = {
                                'pick_number': pick.pick if hasattr(pick, 'pick') else 0,
                                'round': pick.round if hasattr(pick, 'round') else 0,
                                'player_name': player_name,
                                'team_name': team_name,
                                'is_my_pick': is_my_pick
                            }
                            
                            draft_results.append(pick_data)
                            
                            # Track player draft info
                            if is_my_pick:
                                player_draft_info[player_name.lower()].append({
                                    'league_id': league['league_id'],
                                    'league_name': league['league_name'],
                                    'pick_number': pick_data['pick_number'],
                                    'round': pick_data['round']
                                })
                    
                    if draft_results:
                        draft_data.append({
                            'league_id': league['league_id'],
                            'league_name': league['league_name'],
                            'draft_results': sorted(draft_results, key=lambda x: x['pick_number'])
                        })
                
                except Exception as e:
                    print(f"Could not get draft results for {league['league_name']}: {e}")
                    continue
            
            except Exception as e:
                print(f"Error processing league {league.get('league_id')}: {e}")
                continue
        
        return jsonify({
            'draft_data': draft_data,
            'player_draft_info': dict(player_draft_info),
            'total_leagues': len(draft_data)
        })
        
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

if __name__ == '__main__':
    import ssl
    import os
    
    print("🏀 Starting Fantasy Basketball Dashboard...")
    print("📊 Loading projections...")
    get_projections()
    print("✅ Projections loaded!")
    
    # Check if SSL certificates exist, create them if not
    cert_file = 'cert.pem'
    key_file = 'key.pem'
    
    if not os.path.exists(cert_file) or not os.path.exists(key_file):
        print("🔒 Creating self-signed SSL certificate...")
        os.system(f'openssl req -x509 -newkey rsa:4096 -nodes -out {cert_file} -keyout {key_file} -days 365 -subj "/C=US/ST=CA/L=SF/O=RimRunner/CN=localhost"')
    
    # Create SSL context
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert_file, key_file)
    
    print("✅ Ready!")
    print("🔒 Starting RimRunner with HTTPS...")
    print("📱 Open: https://localhost:8000")
    print("⚠️  You'll see a security warning - click 'Advanced' → 'Proceed to localhost'")
    
    app.run(debug=True, port=8000, ssl_context=context, host='0.0.0.0')
