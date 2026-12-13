"""
Data loading utilities for projections and Yahoo API
"""
import pandas as pd
from yahoofantasy import Context, League
from player_matching import normalize_name
import os
from datetime import date

# Projections file - Excel (.xls, .xlsx)
# Default: projections.xls
PROJECTIONS_FILE = os.getenv('PROJECTIONS_FILE', 'projections.xls')

def get_all_user_leagues(persist_key=''):
    """Get all leagues for the current user from Yahoo."""
    try:
        ctx = Context(persist_key=persist_key)
    except Exception as e:
        # If pickle is corrupted, delete it and retry
        if 'pickle' in str(e).lower() or 'unpickling' in str(e).lower():
            print(f"⚠️  Corrupted cache detected, cleaning up...")
            import os
            from yahoofantasy.util.persistence import get_persistence_filename
            cache_file = get_persistence_filename(persist_key)
            if os.path.exists(cache_file):
                os.remove(cache_file)
                print(f"🧹 Deleted corrupted cache: {cache_file}")
            # Retry
            ctx = Context(persist_key=persist_key)
        else:
            raise
    
    all_leagues = []
    
    try:
        # Yahoo names a season by the year it starts (2026-27 is 2026)
        today = date.today()
        leagues = ctx.get_leagues('nba', today.year if today.month >= 9 else today.year - 1)
        for league in leagues:
            all_leagues.append((league.id, league.name))
    except Exception as e:
        print(f"⚠️  Error fetching user leagues: {e}")
    
    return all_leagues

def load_projections():
    """Load projections with z-scores from Excel or CSV file."""
    # Determine which file to use
    projections_file = PROJECTIONS_FILE
    
    # Check if file exists
    if not os.path.exists(projections_file):
        # Try alternate extensions
        for ext in ['.xlsx', '.xls', '.csv']:
            alt_file = 'projections' + ext
            if os.path.exists(alt_file):
                projections_file = alt_file
                break
        else:
            raise FileNotFoundError(
                "No projections file found. Please upload a projections file in Settings."
            )
    
    # Support both Excel and CSV formats
    if projections_file.endswith('.csv'):
        df = pd.read_csv(projections_file)
    else:
        df = pd.read_excel(projections_file, sheet_name=0)
    
    # Calculate total stats from per-game stats
    df['PTS'] = df['p/g'] * df['g']
    df['REB'] = df['r/g'] * df['g']
    df['AST'] = df['a/g'] * df['g']
    df['STL'] = df['s/g'] * df['g']
    df['BLK'] = df['b/g'] * df['g']
    df['3PM'] = df['3/g'] * df['g']
    df['TO'] = df['to/g'] * df['g']
    df['FGA'] = df['fga/g'] * df['g']
    df['FTA'] = df['fta/g'] * df['g']
    
    # Rename z-score columns for clarity
    df = df.rename(columns={
        'pV': 'PTS_z',
        '3V': '3PM_z',
        'rV': 'REB_z',
        'aV': 'AST_z',
        'sV': 'STL_z',
        'bV': 'BLK_z',
        'fg%V': 'FG%_z',
        'ft%V': 'FT%_z',
        'toV': 'TO_z'
    })
    
    return df

def get_yahoo_leagues(persist_key='', projections_df=None):
    """Get all Yahoo leagues for 2025 with user's team name, record, and projections."""
    from yahoo_api import get_team_z_scores
    
    leagues_data = []
    all_leagues = get_all_user_leagues(persist_key)
    
    # Team names to exclude (leagues where you have these team names)
    # No hardcoded exclusions - let frontend handle filtering via settings
    
    if projections_df is None:
        projections_df = load_projections()
    
    for league_id, league_name in all_leagues:
        try:
            ctx = Context(persist_key=persist_key)
            league = League(ctx, league_id)
            
            # Find user's team by checking team ownership
            my_team = None
            teams = []
            ctx_user_guid = ctx.user_guid if hasattr(ctx, 'user_guid') else None
            
            for team in league.teams():
                teams.append({
                    'team_id': team.team_id,
                    'team_name': team.name,
                    'manager': team.manager.nickname
                })
                
                # Check if this is user's team (owned by current user)
                is_my_team = False
                if hasattr(team, 'is_owned_by_current_login') and team.is_owned_by_current_login:
                    is_my_team = True
                elif ctx_user_guid and hasattr(team.manager, 'guid') and team.manager.guid == ctx_user_guid:
                    is_my_team = True
                
                if is_my_team:
                    # Get actual record from standings
                    actual_record = '0-0-0'
                    try:
                        standings = team.standings if hasattr(team, 'standings') else None
                        if standings:
                            wins = standings.wins if hasattr(standings, 'wins') else 0
                            losses = standings.losses if hasattr(standings, 'losses') else 0
                            ties = standings.ties if hasattr(standings, 'ties') else 0
                            actual_record = f"{wins}-{losses}-{ties}"
                    except:
                        pass
                    
                    my_team = {
                        'team_id': team.team_id,
                        'team_name': team.name,
                        'actual_record': actual_record,
                        'projected_rank': 1,
                        'projected_win_pct': 0.750,
                        'top_players': []
                    }
            
            # Get projected standings and top players if we have user's team
            if my_team:
                try:
                    # Get roster and calculate top players
                    my_team_obj = None
                    for team in league.teams():
                        if team.name == my_team['team_name']:
                            my_team_obj = team
                            break
                    
                    if my_team_obj:
                        # Get top 3 players by total value
                        player_values = []
                        try:
                            players_list = my_team_obj.players()
                        except (KeyError, AttributeError) as e:
                            print(f"⚠️  Could not get players for team {my_team['team_name']}: {e}")
                            players_list = []
                        
                        for player in players_list:
                            if hasattr(player, 'name') and hasattr(player.name, 'full'):
                                player_name = player.name.full
                                # Try to find in projections
                                normalized = normalize_name(player_name)
                                exact_match = projections_df[projections_df['Name'].apply(normalize_name) == normalized]
                                
                                if len(exact_match) > 0:
                                    proj = exact_match.iloc[0]
                                else:
                                    from player_matching import match_player
                                    proj = match_player(player_name, projections_df)
                                
                                if proj is not None:
                                    # Calculate total value from z-scores
                                    z_cols = ['PTS_z', 'REB_z', 'AST_z', 'STL_z', 'BLK_z', '3PM_z', 'FG%_z', 'FT%_z', 'TO_z']
                                    total_value = sum(proj[col] if col in proj and pd.notna(proj[col]) else 0 for col in z_cols)
                                    player_values.append({
                                        'name': player_name,
                                        'value': total_value
                                    })
                        
                        # Sort by value and get top 3
                        player_values.sort(key=lambda x: x['value'], reverse=True)
                        my_team['top_players'] = player_values[:3]
                    
                    # Get team rankings and merge with teams data
                    team_z_scores = get_team_z_scores(league_id, projections_df, persist_key=persist_key)
                    
                    # Add projected win % to each team
                    for team in teams:
                        for team_data in team_z_scores:
                            if team_data['team_name'] == team['team_name']:
                                team['projected_win_pct'] = team_data['win_pct']
                                team['total_z'] = team_data.get('total_z', 0)
                                break
                    
                    # Find my team's projected rank
                    for idx, team_data in enumerate(team_z_scores):
                        if team_data['team_name'] == my_team['team_name']:
                            my_team['projected_rank'] = idx + 1
                            my_team['projected_win_pct'] = team_data['win_pct']
                            break
                            
                except Exception as e:
                    print(f"⚠️  Could not get projections for {league_name}: {e}")
                    import traceback
                    traceback.print_exc()
            
            leagues_data.append({
                'league_id': league_id,
                'league_name': league_name,
                'my_team': my_team,
                'num_teams': len(teams),
                'teams': teams
            })
        except Exception as e:
            print(f"⚠️  Error loading {league_name}: {e}")
            leagues_data.append({
                'league_id': league_id,
                'league_name': league_name,
                'error': str(e)
            })
    
    return leagues_data

def get_team_roster(league_id, team_name, persist_key=''):
    """Get roster for a specific team."""
    ctx = Context(persist_key=persist_key)
    league = League(ctx, league_id)
    
    for team in league.teams():
        if team.name == team_name:
            players = []
            for player in team.players():
                if hasattr(player, 'name'):
                    players.append({
                        'name': player.name.full,
                        'team': player.editorial_team_abbr if hasattr(player, 'editorial_team_abbr') else '',
                        'position': ','.join(player.eligible_positions) if hasattr(player, 'eligible_positions') else ''
                    })
            return players
    return []
