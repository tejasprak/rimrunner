"""
Team analysis functions for detailed player breakdown
"""
from yahoofantasy import Context, League
from player_matching import normalize_name, match_player
import pandas as pd


def get_my_team_analysis(league_id, projections_df):
    """Get detailed player-by-player analysis for user's team with league-relative z-scores."""
    import time
    print(f"\n{'='*60}")
    print(f"🏀 STARTING get_my_team_analysis for league {league_id}")
    print(f"🏀 CODE VERSION: {time.time()}")
    print(f"{'='*60}")
    try:
        ctx = Context()
        league = League(ctx, league_id)
        
        # Find user's team
        my_team = None
        for team in league.teams():
            if hasattr(team, 'is_owned_by_current_login') and team.is_owned_by_current_login:
                my_team = team
                break
        
        if not my_team:
            my_team = list(league.teams())[0]
        
        # Get roster with projections
        players_analysis = []
        
        for player in my_team.players():
            if not (hasattr(player, 'name') and hasattr(player.name, 'full')):
                continue
            
            player_name = player.name.full
            
            # Try exact match first
            normalized = normalize_name(player_name)
            exact_match = projections_df[projections_df['Name'].apply(normalize_name) == normalized]
            
            if len(exact_match) > 0:
                proj = exact_match.iloc[0]
            else:
                # Try nickname mapping
                proj = match_player(player_name, projections_df)
                if proj is None:
                    print(f"⚠️  No projection found for: {player_name}")
                    continue
            
            # Get player stats
            # Try to get NBA player ID (simplified - would need full mapping)
            nba_id = None
            # For now, use placeholder - would need NBA API or mapping file
            
            # Debug: Check what columns are available
            if len(players_analysis) == 0:
                print(f"🔍 Available columns in proj: {proj.index.tolist()[:30]}")
                print(f"🔍 Sample values - p/g: {proj.get('p/g', 'NOT FOUND')}, pV: {proj.get('pV', 'NOT FOUND')}")
            
            player_data = {
                'name': player_name,
                'nba_id': nba_id,
                'team': proj['Team'] if 'Team' in proj else '',
                'position': ','.join(player.eligible_positions) if hasattr(player, 'eligible_positions') and isinstance(player.eligible_positions, (list, tuple)) else (str(player.eligible_positions) if hasattr(player, 'eligible_positions') else ''),
                'games': int(proj['g']) if 'g' in proj and pd.notna(proj['g']) else 0,
                'mpg': round(proj['m/g'], 1) if 'm/g' in proj and pd.notna(proj['m/g']) else 0,
                'pts': round(proj['p/g'], 1) if 'p/g' in proj and pd.notna(proj['p/g']) else 0,
                'reb': round(proj['r/g'], 1) if 'r/g' in proj and pd.notna(proj['r/g']) else 0,
                'ast': round(proj['a/g'], 1) if 'a/g' in proj and pd.notna(proj['a/g']) else 0,
                'stl': round(proj['s/g'], 1) if 's/g' in proj and pd.notna(proj['s/g']) else 0,
                'blk': round(proj['b/g'], 1) if 'b/g' in proj and pd.notna(proj['b/g']) else 0,
                'tpm': round(proj['3/g'], 1) if '3/g' in proj and pd.notna(proj['3/g']) else 0,
                'fg_pct': round(proj['fg%'], 3) if 'fg%' in proj and pd.notna(proj['fg%']) else 0,
                'ft_pct': round(proj['ft%'], 3) if 'ft%' in proj and pd.notna(proj['ft%']) else 0,
                'to': round(proj['to/g'], 1) if 'to/g' in proj and pd.notna(proj['to/g']) else 0,
                'z_scores': {
                    'PTS': round(proj['pV'], 2) if 'pV' in proj and pd.notna(proj['pV']) else 0,
                    'REB': round(proj['rV'], 2) if 'rV' in proj and pd.notna(proj['rV']) else 0,
                    'AST': round(proj['aV'], 2) if 'aV' in proj and pd.notna(proj['aV']) else 0,
                    'STL': round(proj['sV'], 2) if 'sV' in proj and pd.notna(proj['sV']) else 0,
                    'BLK': round(proj['bV'], 2) if 'bV' in proj and pd.notna(proj['bV']) else 0,
                    '3PM': round(proj['3V'], 2) if '3V' in proj and pd.notna(proj['3V']) else 0,
                    'FG%': round(proj['fg%V'], 2) if 'fg%V' in proj and pd.notna(proj['fg%V']) else 0,
                    'FT%': round(proj['ft%V'], 2) if 'ft%V' in proj and pd.notna(proj['ft%V']) else 0,
                    'TO': round(proj['toV'], 2) if 'toV' in proj and pd.notna(proj['toV']) else 0,
                }
            }
            
            # Calculate total value
            player_data['total_value'] = round(sum(player_data['z_scores'].values()), 2)
            
            # Debug first player
            if len(players_analysis) == 0:
                print(f"🔍 First player data: {player_name}")
                print(f"   pts: {player_data['pts']}, pts_z: {player_data['z_scores']['PTS']}")
                print(f"   reb: {player_data['reb']}, reb_z: {player_data['z_scores']['REB']}")
                print(f"   total_value: {player_data['total_value']}")
            
            players_analysis.append(player_data)
        
        # Sort by total value descending
        players_analysis.sort(key=lambda x: x['total_value'], reverse=True)
        
        result = {
            'team_name': my_team.name,
            'manager': my_team.manager.nickname if hasattr(my_team.manager, 'nickname') else 'You',
            'players': players_analysis
        }
        
        print(f"\n✅ SUCCESS: Returning {len(players_analysis)} players")
        print(f"   Team: {result['team_name']} ({result['manager']})")
        if players_analysis:
            print(f"   Top player: {players_analysis[0]['name']} - Total: {players_analysis[0]['total_value']}")
            print(f"   Sample stats: pts={players_analysis[0]['pts']}, pts_z={players_analysis[0]['pts_z']}")
        print(f"{'='*60}\n")
        
        return result
        
    except Exception as e:
        print(f"⚠️  Error in get_my_team_analysis: {e}")
        import traceback
        traceback.print_exc()
        return {'error': str(e)}
