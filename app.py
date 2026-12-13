"""
Fantasy Basketball Dashboard
Main Flask application
"""
from flask import Flask, render_template, jsonify, request, session, redirect, url_for, flash
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from authlib.integrations.flask_client import OAuth
from data_loader import load_projections, get_yahoo_leagues
from analytics import calculate_player_value, simulate_matchup
from models import db, User, League
import os
import json
from requests_oauthlib import OAuth2Session
from datetime import datetime

app = Flask(__name__)
app.secret_key = os.getenv('SECRET_KEY', os.urandom(24))

# Database configuration
DEMO_MODE = os.getenv('DEMO_MODE') == '1'
app.config['SQLALCHEMY_DATABASE_URI'] = os.getenv('DATABASE_URL', 'sqlite:///rimrunner.db')
if DEMO_MODE:
    # Always a throwaway database, so sample data never lands in a real one
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:////tmp/rimrunner-demo.db'
if app.config['SQLALCHEMY_DATABASE_URI'].startswith('postgres://'):
    app.config['SQLALCHEMY_DATABASE_URI'] = app.config['SQLALCHEMY_DATABASE_URI'].replace('postgres://', 'postgresql://', 1)
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# Initialize extensions
db.init_app(app)
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

# Google OAuth setup
oauth = OAuth(app)
google = oauth.register(
    name='google',
    client_id=os.getenv('GOOGLE_CLIENT_ID'),
    client_secret=os.getenv('GOOGLE_CLIENT_SECRET'),
    server_metadata_url='https://accounts.google.com/.well-known/openid-configuration',
    client_kwargs={'scope': 'openid email profile'}
)

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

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
    if DEMO_MODE:
        # Per visitor, so never cached globally
        from demo import yahoo_frame
        return yahoo_frame()
    if _projections_cache is None:
        _projections_cache = load_projections()
    return _projections_cache

@app.route('/')
@app.route('/app')
@login_required
def index():
    """Main dashboard page. In demo mode, / is the front page instead."""
    if DEMO_MODE and request.path == '/':
        from demo import front_page
        return front_page()

    # Check if projections file exists
    projections_exists = False
    for ext in ['.xls', '.xlsx', '.csv']:
        if os.path.exists('projections' + ext):
            projections_exists = True
            break
    
    if not projections_exists and not DEMO_MODE:
        flash('Please upload a projections file to get started', 'error')
        return redirect(url_for('settings'))
    
    # Check if Yahoo is connected
    if not current_user.yahoo_connected:
        return render_template('connect_yahoo.html')
    
    try:
        # Load leagues from database (fast!)
        leagues = League.query.filter_by(user_id=current_user.id).all()
        
        # Convert to dict format for template
        leagues_data = []
        for league in leagues:
            league_dict = {
                'league_id': league.league_id,
                'league_name': league.league_name,
                'my_team_name': league.my_team_name,
                'my_team_record': league.my_team_record
            }
            
            # Add team projections if available
            if league.team_projections:
                try:
                    teams = json.loads(league.team_projections)
                    
                    # Sort teams by projected win percentage to get projected standings
                    teams_with_pct = []
                    for team in teams:
                        win_pct = team.get('projected_win_pct', team.get('win_pct', 0))
                        teams_with_pct.append({
                            'team_name': team.get('team_name'),
                            'win_pct': win_pct
                        })
                    
                    # Sort by win percentage descending
                    teams_with_pct.sort(key=lambda x: x['win_pct'], reverse=True)
                    
                    # Find my team's projected rank
                    for idx, team in enumerate(teams_with_pct):
                        if team['team_name'] == league.my_team_name:
                            league_dict['projected_rank'] = idx + 1
                            league_dict['projected_win_pct'] = team['win_pct']
                            break
                except Exception as e:
                    print(f"Error parsing projections: {e}")
            
            leagues_data.append(league_dict)
        
        return render_template('index.html', leagues=leagues_data)
    except Exception as e:
        print(f"Error loading leagues: {e}")
        import traceback
        traceback.print_exc()
        flash('Error loading leagues', 'error')
        return redirect(url_for('login'))

@app.route('/login')
def login():
    """Login page - Google OAuth only"""
    if current_user.is_authenticated:
        return redirect(url_for('index'))
    
    if not YAHOO_CLIENT_ID or not YAHOO_CLIENT_SECRET:
        return render_template('setup.html')
    
    return render_template('login.html')

@app.route('/admin/bypass')
def admin_bypass():
    """Admin bypass for local development only"""
    if not app.debug:
        return "Not available in production", 403
    
    # Find or create admin user
    user = User.query.filter_by(email='admin@local.dev').first()
    if not user:
        user = User(
            google_id='admin_local',
            email='admin@local.dev',
            name='Local Admin'
        )
        db.session.add(user)
        db.session.commit()
    
    login_user(user)
    flash('Logged in as admin (local dev only)', 'success')
    return redirect(url_for('index'))

@app.route('/auth/google')
def auth_google():
    """Initiate Google OAuth"""
    # Build redirect URI
    redirect_uri = url_for('auth_google_callback', _external=True)
    # For local development, use HTTP if HTTPS fails
    if 'localhost' in redirect_uri or '127.0.0.1' in redirect_uri:
        redirect_uri = redirect_uri.replace('https://', 'http://')
    
    print(f"Google OAuth redirect URI: {redirect_uri}")
    return google.authorize_redirect(redirect_uri)

@app.route('/auth/google/callback')
def auth_google_callback():
    """Google OAuth callback"""
    try:
        token = google.authorize_access_token()
        user_info = token.get('userinfo')
        
        if not user_info:
            flash('Failed to get user info from Google', 'error')
            return redirect(url_for('login'))
        
        # Find or create user
        user = User.query.filter_by(google_id=user_info['sub']).first()
        
        if not user:
            user = User(
                google_id=user_info['sub'],
                email=user_info['email'],
                name=user_info.get('name'),
                picture=user_info.get('picture')
            )
            db.session.add(user)
        else:
            # Update user info
            user.name = user_info.get('name')
            user.picture = user_info.get('picture')
        
        user.last_login = datetime.utcnow()
        db.session.commit()
        
        login_user(user)
        
        # Check if projections file exists
        projections_exists = False
        for ext in ['.xls', '.xlsx', '.csv']:
            if os.path.exists('projections' + ext):
                projections_exists = True
                break
        
        if not projections_exists:
            flash('Welcome! Please upload a projections file to get started.', 'success')
            return redirect(url_for('settings'))
        
        # Check if Yahoo is connected
        if not user.yahoo_connected:
            flash('Welcome! Please connect your Yahoo Fantasy account to get started.', 'success')
        else:
            flash('Welcome back!', 'success')
        
        return redirect(url_for('index'))
        
    except Exception as e:
        print(f"Google OAuth error: {e}")
        import traceback
        traceback.print_exc()
        flash('Authentication failed. Please try again.', 'error')
        return redirect(url_for('login'))

@app.route('/auth/yahoo')
@login_required
def auth_yahoo():
    """Initiate Yahoo OAuth flow."""
    if not YAHOO_CLIENT_ID or not YAHOO_CLIENT_SECRET:
        flash('Yahoo OAuth not configured', 'error')
        return redirect(url_for('login'))
    
    yahoo = OAuth2Session(YAHOO_CLIENT_ID, redirect_uri=YAHOO_REDIRECT_URI)
    authorization_url, state = yahoo.authorization_url(AUTHORIZATION_BASE_URL)
    
    # State is used to prevent CSRF, keep this for later
    session['oauth_state'] = state
    return redirect(authorization_url)

@app.route('/callback')
@login_required
def callback():
    """Yahoo OAuth callback - sync all data"""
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
        
        # Save tokens to user account
        from datetime import timedelta
        current_user.yahoo_access_token = token.get('access_token')
        current_user.yahoo_refresh_token = token.get('refresh_token')
        if token.get('expires_in'):
            current_user.yahoo_token_expires = datetime.utcnow() + timedelta(seconds=token.get('expires_in'))
        current_user.yahoo_connected = True
        db.session.commit()
        
        # Save to yahoofantasy format for sync
        save_token_to_yahoofantasy(token)
        
        # Show syncing page
        return redirect(url_for('sync_leagues'))
        
    except Exception as e:
        print(f"OAuth callback error: {e}")
        import traceback
        traceback.print_exc()
        flash(f'Authentication failed: {str(e)}', 'error')
        return redirect(url_for('index'))

@app.route('/sync')
@login_required
def sync_leagues():
    """Show loading page and redirect to actual sync"""
    return render_template('syncing.html')

@app.route('/sync/process')
@login_required
def sync_process():
    """Sync all Yahoo leagues to database"""
    try:
        # Check if user has Yahoo tokens
        if not current_user.yahoo_access_token or not current_user.yahoo_refresh_token:
            flash('Please connect your Yahoo account first', 'error')
            return redirect(url_for('auth_yahoo'))
        
        # Restore tokens to yahoofantasy format
        from time import time
        token = {
            'access_token': current_user.yahoo_access_token,
            'refresh_token': current_user.yahoo_refresh_token,
            'expires_in': 3600  # Default 1 hour
        }
        if current_user.yahoo_token_expires:
            expires_in = int((current_user.yahoo_token_expires - datetime.utcnow()).total_seconds())
            if expires_in > 0:
                token['expires_in'] = expires_in
        
        save_token_to_yahoofantasy(token)
        
        # Clean any corrupted pickle files first
        persist_key = get_user_persist_key()
        import os
        from yahoofantasy.util.persistence import get_persistence_filename
        cache_file = get_persistence_filename(persist_key)
        if os.path.exists(cache_file):
            try:
                os.remove(cache_file)
                print(f"🧹 Cleaned cache: {cache_file}")
            except:
                pass
        
        # Get leagues from Yahoo API
        print("🔄 Fetching leagues from Yahoo...")
        projections = get_projections()
        leagues_data = get_yahoo_leagues(persist_key, projections)
        print(f"✅ Got {len(leagues_data)} leagues")
        
        # Delete old leagues for this user
        League.query.filter_by(user_id=current_user.id).delete()
        
        # Save each league to database
        for league_data in leagues_data:
            print(f"💾 Saving league: {league_data.get('league_name')}")
            
            # Extract my team info
            my_team = league_data.get('my_team', {})
            my_team_name = my_team.get('team_name', '')
            my_team_record = my_team.get('record', '')
            
            # Build team projections list
            teams = league_data.get('teams', [])
            print(f"   Teams: {len(teams)}")
            
            # Get full team z-score analysis
            from yahoo_api import get_team_z_scores
            from yahoo_api_team_analysis import get_my_team_analysis
            team_z_scores = []
            my_team_roster = []
            try:
                team_z_scores = get_team_z_scores(league_data['league_id'], projections, persist_key=persist_key)
                print(f"   Got z-scores for {len(team_z_scores)} teams")
            except Exception as e:
                print(f"   ⚠️ Could not get z-scores: {e}")
            
            # Get full roster with player stats
            try:
                my_team_data = get_my_team_analysis(league_data['league_id'], projections, persist_key=persist_key)
                if 'players' in my_team_data:
                    my_team_roster = my_team_data['players']
                    print(f"   Got roster with {len(my_team_roster)} players")
            except Exception as e:
                print(f"   ⚠️ Could not get roster: {e}")
            
            # Get transactions
            transactions_data = []
            try:
                from yahoo_api import get_league_transactions
                transactions_data = get_league_transactions(league_data['league_id'], limit=20, persist_key=persist_key)
                print(f"   Got {len(transactions_data)} transactions")
            except Exception as e:
                print(f"   ⚠️ Could not get transactions: {e}")
            
            # Get current matchup
            matchup_data = None
            try:
                from yahoo_api import get_current_matchup
                matchup_data = get_current_matchup(league_data['league_id'], projections, persist_key=persist_key)
                if matchup_data and not matchup_data.get('error'):
                    print(f"   Got matchup vs {matchup_data.get('opponent_name', 'Unknown')}")
                else:
                    print(f"   {matchup_data.get('error', 'No matchup data')}")
            except Exception as e:
                print(f"   ⚠️ Could not get matchup: {e}")
            league = League(
                user_id=current_user.id,
                league_id=league_data['league_id'],
                league_name=league_data['league_name'],
                my_team_name=my_team_name,
                my_team_record=my_team_record,
                standings=json.dumps(teams),
                team_projections=json.dumps(team_z_scores if team_z_scores else teams),
                roster=json.dumps(my_team_roster),
                transactions=json.dumps(transactions_data),
                matchup=json.dumps(matchup_data),
                free_agents=json.dumps([])  # Empty for now
            )
            if DEMO_MODE:
                from demo import clean_league
                clean_league(league)
            db.session.add(league)
        
        current_user.last_sync = datetime.utcnow()
        db.session.commit()
        
        flash(f'Successfully synced {len(leagues_data)} leagues!', 'success')
        return redirect(url_for('index'))
        
    except Exception as e:
        print(f"Sync error: {e}")
        import traceback
        traceback.print_exc()
        flash('Error syncing leagues. Please try again.', 'error')
        return redirect(url_for('index'))

@app.route('/logout')
@login_required
def logout():
    """Logout user."""
    logout_user()
    session.clear()
    flash('You have been logged out', 'success')
    return redirect(url_for('login'))

def get_user_persist_key():
    """Get unique persist key for current user based on Yahoo user GUID."""
    import os
    
    # Create sessions directory if it doesn't exist
    sessions_dir = 'sessions'
    if not os.path.exists(sessions_dir):
        os.makedirs(sessions_dir)
    
    # Use Yahoo user GUID as the persist key (unique per Yahoo account)
    if 'yahoo_user_guid' in session:
        user_key = f"yahoo_{session['yahoo_user_guid']}"
    else:
        # Fallback to session ID if Yahoo GUID not available yet
        if 'session_id' not in session:
            import uuid
            session['session_id'] = str(uuid.uuid4())
        user_key = session['session_id']
    
    # Return path with sessions/ prefix
    return os.path.join(sessions_dir, user_key)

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

@app.route('/settings')
@login_required
def settings():
    """Settings page."""
    # Check if projections file exists
    current_projections = None
    if os.path.exists('projections.xls') or os.path.exists('projections.xlsx'):
        try:
            proj_df = get_projections()
            current_projections = {'players': len(proj_df)}
        except:
            pass
    
    return render_template('settings.html', current_projections=current_projections)

@app.route('/upload-projections', methods=['POST'])
@login_required
def upload_projections():
    """Upload projections file."""
    if 'projections_file' not in request.files:
        flash('No file uploaded', 'error')
        return redirect(url_for('settings'))
    
    file = request.files['projections_file']
    if file.filename == '':
        flash('No file selected', 'error')
        return redirect(url_for('settings'))
    
    if not file.filename.endswith(('.xls', '.xlsx')):
        flash('Invalid file type. Please upload .xls or .xlsx only', 'error')
        return redirect(url_for('settings'))
    
    # Check file size (1MB = 1048576 bytes)
    file.seek(0, os.SEEK_END)
    file_size = file.tell()
    file.seek(0)
    
    if file_size > 1048576:  # 1MB
        flash('File too large. Maximum size is 1MB', 'error')
        return redirect(url_for('settings'))
    
    try:
        # Save file
        filename = 'projections.xls' if file.filename.endswith('.xls') else 'projections.xlsx'
        file.save(filename)
        
        # Clear cache to force reload
        global _projections_cache
        _projections_cache = None
        
        # Test load
        proj_df = get_projections()
        
        flash(f'Successfully uploaded projections with {len(proj_df)} players!', 'success')
        
        # If Yahoo not connected, redirect to connect page
        if not current_user.yahoo_connected:
            flash('Now connect your Yahoo Fantasy account to sync your leagues.', 'success')
            return redirect(url_for('index'))
        
    except Exception as e:
        flash(f'Error uploading file: {str(e)}', 'error')
        import traceback
        traceback.print_exc()
    
    return redirect(url_for('settings'))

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
@login_required
def api_league_detail(league_id):
    """Get detailed league info from database."""
    try:
        # Load from database (instant!)
        league = League.query.filter_by(
            user_id=current_user.id,
            league_id=league_id
        ).first()
        
        if not league:
            return jsonify({'error': 'League not found'}), 404
        
        # Parse cached data
        teams = json.loads(league.standings) if league.standings else []
        
        # Format standings for frontend (sort by projected win %)
        standings = []
        for idx, team in enumerate(sorted(teams, key=lambda x: x.get('projected_win_pct', 0), reverse=True)):
            # Parse record if available
            wins, losses, ties = team.get('wins', 0), team.get('losses', 0), team.get('ties', 0)
            if team['team_name'] == league.my_team_name and league.my_team_record:
                try:
                    record_parts = league.my_team_record.split('-')
                    wins = int(record_parts[0]) if len(record_parts) > 0 and record_parts[0] else 0
                    losses = int(record_parts[1]) if len(record_parts) > 1 and record_parts[1] else 0
                    ties = int(record_parts[2]) if len(record_parts) > 2 and record_parts[2] else 0
                except (ValueError, IndexError):
                    pass
            
            standings.append({
                'rank': idx + 1,
                'team_name': team.get('team_name', ''),
                'manager': team.get('manager', ''),
                'wins': wins,
                'losses': losses,
                'ties': ties
            })
        
        roster = json.loads(league.roster) if league.roster else []
        transactions = json.loads(league.transactions) if league.transactions else []
        matchup = json.loads(league.matchup) if league.matchup else {'error': 'No matchup data available. Click "Sync from Yahoo" to refresh.'}
        free_agents = json.loads(league.free_agents) if league.free_agents else []
        
        # Parse team projections (z-scores)
        team_z_scores = json.loads(league.team_projections) if league.team_projections else []
        
        return jsonify({
            'league_id': league_id,
            'league_name': league.league_name,
            'my_team_name': league.my_team_name,
            'standings': standings,
            'transactions': transactions,
            'current_matchup': matchup if matchup else {'error': 'No matchup data'},
            'free_agents': free_agents,
            'team_z_scores': team_z_scores,
            'my_team_analysis': {
                'team_name': league.my_team_name,
                'record': league.my_team_record,
                'players': roster,
                'error': None if roster else 'Roster data not available. Try syncing again.'
            }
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
@login_required
def api_portfolio():
    """Get portfolio analysis - players owned across multiple leagues from database."""
    from collections import defaultdict
    
    try:
        # Get hidden leagues from query parameter
        hidden_leagues_param = request.args.get('hidden_leagues', '')
        hidden_leagues = hidden_leagues_param.split(',') if hidden_leagues_param else []
        
        # Load leagues from database
        leagues = League.query.filter_by(user_id=current_user.id).all()
        
        # Track player ownership across leagues
        player_ownership = defaultdict(lambda: {
            'leagues': [],
            'total_leagues': 0,
            'player_name': '',
            'stats': {}
        })
        
        for league in leagues:
            # Skip hidden leagues
            if league.league_id in hidden_leagues:
                continue
            
            try:
                # Get roster from database
                roster = json.loads(league.roster) if league.roster else []
                
                if not roster:
                    continue
                
                # Process each player in roster
                for player in roster:
                    player_name = player.get('name', '')
                    if not player_name:
                        continue
                    
                    player_key = player_name.lower()
                    
                    player_ownership[player_key]['player_name'] = player_name
                    player_ownership[player_key]['total_leagues'] += 1
                    player_ownership[player_key]['leagues'].append({
                        'league_id': league.league_id,
                        'league_name': league.league_name,
                        'team_name': league.my_team_name
                    })
                    
                    # Use stats from roster (already calculated during sync)
                    if player_ownership[player_key]['stats'] == {}:
                        player_ownership[player_key]['stats'] = {
                            'ppg': player.get('pts', 0),
                            'rpg': player.get('reb', 0),
                            'apg': player.get('ast', 0),
                            'total_value': player.get('total_value', 0)
                        }
            
            except Exception as e:
                print(f"Error processing league {league.league_id}: {e}")
                import traceback
                traceback.print_exc()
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
            'total_leagues': len(leagues)
        })
        
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

@app.route('/api/draft-results')
@login_required
def api_draft_results():
    """Get draft results for all leagues."""
    from yahoofantasy import Context, League
    from collections import defaultdict
    
    try:
        # Restore tokens for Yahoo API access
        if not current_user.yahoo_access_token or not current_user.yahoo_refresh_token:
            return jsonify({'error': 'Please connect your Yahoo account first'}), 401
        
        from time import time
        token = {
            'access_token': current_user.yahoo_access_token,
            'refresh_token': current_user.yahoo_refresh_token,
            'expires_in': 3600
        }
        if current_user.yahoo_token_expires:
            expires_in = int((current_user.yahoo_token_expires - datetime.utcnow()).total_seconds())
            if expires_in > 0:
                token['expires_in'] = expires_in
        
        save_token_to_yahoofantasy(token)
        
        # Get hidden leagues from query parameter
        hidden_leagues_param = request.args.get('hidden_leagues', '')
        hidden_leagues = hidden_leagues_param.split(',') if hidden_leagues_param else []
        
        persist_key = get_user_persist_key()
        projections = get_projections()
        leagues = get_yahoo_leagues(persist_key, projections)
        ctx = Context(persist_key=persist_key)
        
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

@app.context_processor
def inject_demo():
    return {'demo': DEMO_MODE}

if DEMO_MODE:
    app.config['YAHOO_READY'] = bool(YAHOO_CLIENT_ID and YAHOO_CLIENT_SECRET)
    app.config['YAHOO_REDIRECT_URI'] = YAHOO_REDIRECT_URI
    from demo import init_demo
    init_demo(app)

if __name__ == '__main__':
    import ssl
    import os
    
    print("🏀 Starting Fantasy Basketball Dashboard...")
    
    # Initialize database
    with app.app_context():
        db.create_all()
        print("✅ Database initialized!")
    
    print("📊 Loading projections...")
    get_projections()
    print("✅ Projections loaded!")
    
    # Only use SSL for local development
    use_ssl = os.getenv('USE_SSL', 'true').lower() == 'true'
    
    if use_ssl:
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
        print("💡 For local dev without SSL: http://localhost:8000/admin/bypass")
        print("⚠️  You'll see a security warning - click 'Advanced' → 'Proceed to localhost'")
        
        app.run(debug=True, port=8000, ssl_context=context, host='0.0.0.0')
    else:
        print("✅ Ready!")
        print("🌐 Starting RimRunner with HTTP...")
        print("📱 Open: http://localhost:8000/admin/bypass")
        
        app.run(debug=True, port=8000, host='0.0.0.0')
