"""
Team analysis functions for detailed player breakdown
"""
from yahoofantasy import Context, League
from player_matching import normalize_name, match_player
import pandas as pd


def get_my_team_analysis(league_id, projections_df, persist_key=''):
    """Get detailed player-by-player analysis for user's team with league-relative z-scores."""
    import time
    print(f"\n{'='*60}")
    print(f"🏀 STARTING get_my_team_analysis for league {league_id}")
    print(f"🏀 CODE VERSION: {time.time()}")
    print(f"{'='*60}")
    try:
        ctx = Context(persist_key=persist_key)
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
            
            # Debug position structure for first player
            if len(players_analysis) == 0 and hasattr(player, 'eligible_positions'):
                print(f"🔍 Position structure: {type(player.eligible_positions)} = {player.eligible_positions}")
            
            # Handle position formatting
            position_str = ''
            if hasattr(player, 'eligible_positions'):
                if isinstance(player.eligible_positions, dict) and 'position' in player.eligible_positions:
                    # Dict with 'position' key containing list
                    position_str = ','.join(player.eligible_positions['position'])
                elif isinstance(player.eligible_positions, (list, tuple)):
                    # Direct list/tuple
                    position_str = ','.join(player.eligible_positions)
                else:
                    # Fallback to string representation
                    position_str = str(player.eligible_positions)
            
            player_data = {
                'name': player_name,
                'nba_id': nba_id,
                'team': str(proj['Team']) if 'Team' in proj else '',
                'position': position_str,
                'games': int(proj['g']) if 'g' in proj and pd.notna(proj['g']) else 0,
                'mpg': float(round(proj['m/g'], 1)) if 'm/g' in proj and pd.notna(proj['m/g']) else 0.0,
                'pts': float(round(proj['p/g'], 1)) if 'p/g' in proj and pd.notna(proj['p/g']) else 0.0,
                'reb': float(round(proj['r/g'], 1)) if 'r/g' in proj and pd.notna(proj['r/g']) else 0.0,
                'ast': float(round(proj['a/g'], 1)) if 'a/g' in proj and pd.notna(proj['a/g']) else 0.0,
                'stl': float(round(proj['s/g'], 1)) if 's/g' in proj and pd.notna(proj['s/g']) else 0.0,
                'blk': float(round(proj['b/g'], 1)) if 'b/g' in proj and pd.notna(proj['b/g']) else 0.0,
                'tpm': float(round(proj['3/g'], 1)) if '3/g' in proj and pd.notna(proj['3/g']) else 0.0,
                'fg_pct': float(round(proj['fg%'], 3)) if 'fg%' in proj and pd.notna(proj['fg%']) else 0.0,
                'ft_pct': float(round(proj['ft%'], 3)) if 'ft%' in proj and pd.notna(proj['ft%']) else 0.0,
                'to': float(round(proj['to/g'], 1)) if 'to/g' in proj and pd.notna(proj['to/g']) else 0.0,
                'z_scores': {
                    'PTS': float(round(proj['PTS_z'], 2)) if 'PTS_z' in proj and pd.notna(proj['PTS_z']) else 0.0,
                    'REB': float(round(proj['REB_z'], 2)) if 'REB_z' in proj and pd.notna(proj['REB_z']) else 0.0,
                    'AST': float(round(proj['AST_z'], 2)) if 'AST_z' in proj and pd.notna(proj['AST_z']) else 0.0,
                    'STL': float(round(proj['STL_z'], 2)) if 'STL_z' in proj and pd.notna(proj['STL_z']) else 0.0,
                    'BLK': float(round(proj['BLK_z'], 2)) if 'BLK_z' in proj and pd.notna(proj['BLK_z']) else 0.0,
                    '3PM': float(round(proj['3PM_z'], 2)) if '3PM_z' in proj and pd.notna(proj['3PM_z']) else 0.0,
                    'FG%': float(round(proj['FG%_z'], 2)) if 'FG%_z' in proj and pd.notna(proj['FG%_z']) else 0.0,
                    'FT%': float(round(proj['FT%_z'], 2)) if 'FT%_z' in proj and pd.notna(proj['FT%_z']) else 0.0,
                    'TO': float(round(proj['TO_z'], 2)) if 'TO_z' in proj and pd.notna(proj['TO_z']) else 0.0,
                }
            }
            
            # Calculate total value
            player_data['total_value'] = float(round(sum(player_data['z_scores'].values()), 2))
            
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
            print(f"   Sample stats: pts={players_analysis[0]['pts']}, pts_z={players_analysis[0]['z_scores']['PTS']}")
        print(f"{'='*60}\n")
        
        return result
        
    except Exception as e:
        print(f"⚠️  Error in get_my_team_analysis: {e}")
        import traceback
        traceback.print_exc()
        return {'error': str(e)}
