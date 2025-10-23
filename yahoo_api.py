"""
Yahoo Fantasy API integration for league data
"""
from yahoofantasy import Context, League
from player_matching import normalize_name, match_player
import pandas as pd
from yahoo_api_team_analysis import get_my_team_analysis

def get_league_standings(league_id):
    """Get current standings for a league."""
    ctx = Context()
    league = League(ctx, league_id)
    
    standings = []
    
    # Use teams() which is more reliable
    for i, team in enumerate(league.teams()):
        try:
            standings.append({
                'rank': i + 1,
                'team_name': team.name,
                'manager': team.manager.nickname if hasattr(team.manager, 'nickname') else 'Unknown',
                'wins': 0,  # Will be populated from scoreboard if available
                'losses': 0,
                'ties': 0,
            })
        except Exception as e:
            print(f"⚠️  Error processing team: {e}")
    
    return standings

def get_league_transactions(league_id, limit=None, persist_key=''):
    """Get recent transactions for a league."""
    try:
        # Get league and transactions
        ctx = Context(persist_key=persist_key)
        league = League(ctx, league_id)
        
        # Find user's team name
        my_team_name = None
        for team in league.teams():
            if hasattr(team, 'is_owned_by_current_login') and team.is_owned_by_current_login:
                my_team_name = team.name
                break
        
        # Get transactions from API
        try:
            raw_transactions = league.transactions()
        except (KeyError, AttributeError) as e:
            # No transactions available
            print(f"   No transactions found: {e}")
            return []
        
        transactions = []
        for i, txn in enumerate(raw_transactions):
            if limit and i >= limit:
                break
            
            # Process each transaction
            txn_data = {
                'type': txn.type,
                'timestamp': txn.timestamp if hasattr(txn, 'timestamp') else '',
                'status': txn.status if hasattr(txn, 'status') else 'successful',
                'players': [],
                'team': None,
                'is_my_team': False
            }
            
            # Add FAAB bid if present
            if hasattr(txn, 'faab_bid') and txn.faab_bid:
                txn_data['faab_bid'] = txn.faab_bid
            
            # Process involved players
            for player in txn.involved_players:
                player_data = {
                    'name': player.name.full if hasattr(player.name, 'full') else str(player.name),
                    'transaction_type': player.transaction_data.type if hasattr(player, 'transaction_data') else 'unknown'
                }
                
                # Determine team
                from_team = player.from_team
                to_team = player.to_team
                
                # Set team name for display
                if hasattr(to_team, 'name'):
                    team_name = to_team.name
                elif isinstance(to_team, str):
                    team_name = to_team
                elif hasattr(from_team, 'name'):
                    team_name = from_team.name
                elif isinstance(from_team, str):
                    team_name = from_team
                else:
                    team_name = 'Unknown'
                
                if not txn_data['team']:
                    txn_data['team'] = team_name
                
                # Check if it's my team
                if my_team_name and team_name and (
                    my_team_name.lower() in team_name.lower() or 
                    team_name.lower() in my_team_name.lower()
                ):
                    txn_data['is_my_team'] = True
                
                txn_data['players'].append(player_data)
            
            transactions.append(txn_data)
        
        print(f"✅ Loaded {len(transactions)} transactions from API")
        return transactions
        
    except Exception as e:
        print(f"⚠️  Error in get_league_transactions: {e}")
        import traceback
        traceback.print_exc()
        return []

def get_current_matchup(league_id, projections_df, persist_key=''):
    """Get current week's matchup for user's team with detailed category breakdown."""
    from analytics import calculate_team_totals, simulate_matchup
    
    try:
        ctx = Context(persist_key=persist_key)
        league = League(ctx, league_id)
        
        # Force load league settings to populate start_week/end_week
        try:
            _ = league.settings()
        except:
            pass
        
        # Find user's team
        my_team = None
        opponent_team = None
        opponent_team_name = None
        my_team_name = None
        
        teams = list(league.teams())
        if len(teams) < 2:
            return {'error': 'Not enough teams for matchup'}
        
        # Find current user's team
        for team in teams:
            if hasattr(team, 'is_owned_by_current_login') and team.is_owned_by_current_login:
                my_team = team
                my_team_name = team.name
                break
        
        # If we can't find user's team, use first team
        if my_team is None:
            my_team = teams[0]
            my_team_name = teams[0].name
        
        # Initialize live stats
        my_live_stats = {}
        opp_live_stats = {}
        current_week = 1
        matchups_list = []
        
        # Get current week and matchups
        try:
            # Try to get matchups using scoreboard (simpler API)
            if hasattr(league, 'scoreboard'):
                try:
                    scoreboard = league.scoreboard()
                    if scoreboard and hasattr(scoreboard, 'matchups'):
                        matchups_list = scoreboard.matchups
                        current_week = scoreboard.week if hasattr(scoreboard, 'week') else 1
                        print(f"🔍 Found {len(matchups_list)} matchups from scoreboard")
                except Exception as e:
                    print(f"   scoreboard() failed: {e}")
            
            # Fallback: try weeks() method
            if not matchups_list and hasattr(league, 'weeks'):
                try:
                    weeks = league.weeks()
                    if weeks:
                        # Get current week (last week in list is usually current)
                        current_week_obj = weeks[-1]
                        current_week = len(weeks)
                        
                        if hasattr(current_week_obj, 'matchups'):
                            matchups_list = current_week_obj.matchups()
                            print(f"🔍 Found {len(matchups_list)} matchups in week {current_week}")
                except Exception as e:
                    print(f"   weeks() failed: {e}")
            
            if not matchups_list:
                print(f"   No matchup data available")
                return {'error': 'Matchup data not available. Season may not have started yet.'}
            
            print(f"🔍 Processing {len(matchups_list)} matchups")
            
            # Find my team's matchup
            my_matchup = None
            for matchup in matchups_list:
                # Check if my_team is in this matchup
                if hasattr(matchup, 'team1') and hasattr(matchup, 'team2'):
                    if matchup.team1.name == my_team_name or matchup.team2.name == my_team_name:
                        my_matchup = matchup
                        break
            
            if not my_matchup:
                print(f"   Could not find matchup for {my_team_name}")
                return {'error': f'No matchup found for {my_team_name}'}
            
            # Determine which team is mine and which is opponent
            if my_matchup.team1.name == my_team_name:
                my_team_obj = my_matchup.team1
                opponent_team = my_matchup.team2
            else:
                my_team_obj = my_matchup.team2
                opponent_team = my_matchup.team1
            
            print(f"🔍 Found matchup: {my_team_obj.name} vs {opponent_team.name}")
            
            # Get live stats from matchup
            stat_map = {
                '12': 'PTS', '15': 'REB', '16': 'AST', 
                '17': 'STL', '18': 'BLK', '10': '3PM',
                '9': 'FG%', '13': 'FT%', '19': 'TO'
            }
            
            # Extract stats from matchup
            if hasattr(my_matchup, 'team1_stats') and hasattr(my_matchup, 'team2_stats'):
                team1_stats_list = my_matchup.team1_stats
                team2_stats_list = my_matchup.team2_stats
                
                # Determine which stats belong to my team
                if my_matchup.team1.name == my_team_name:
                    my_stats_list = team1_stats_list
                    opp_stats_list = team2_stats_list
                else:
                    my_stats_list = team2_stats_list
                    opp_stats_list = team1_stats_list
                
                # Parse stats
                for my_stat, opp_stat in zip(my_stats_list, opp_stats_list):
                    stat_name = my_stat.display if hasattr(my_stat, 'display') else ''
                    # Map to our standard names
                    for key, val in stat_map.items():
                        if val in stat_name or stat_name.startswith(val):
                            my_live_stats[val] = float(my_stat.value) if hasattr(my_stat, 'value') else 0
                            opp_live_stats[val] = float(opp_stat.value) if hasattr(opp_stat, 'value') else 0
                            break
                
                print(f"   Got live stats: {len(my_live_stats)} categories")
            
            current_week = current_week_num
            opponent_team_name = opponent_team.name
            
        except Exception as e:
            print(f"   Error getting matchup: {e}")
            import traceback
            traceback.print_exc()
            # Continue with projections only
            pass
            for matchup in matchups_list:
                print(f"🔍 Checking matchup, has teams: {hasattr(matchup, 'teams')}")
                # Check if my_team is in this matchup
                if hasattr(matchup, 'teams') and len(matchup.teams) == 2:
                    team1, team2 = matchup.teams
                    
                    # Determine which team is mine
                    if team1.team_id == my_team.team_id:
                        opponent_team = team2
                        my_matchup_team = team1
                        opp_matchup_team = team2
                    elif team2.team_id == my_team.team_id:
                        opponent_team = team1
                        my_matchup_team = team2
                        opp_matchup_team = team1
                    else:
                        continue
                    
                    # Get week
                    if hasattr(matchup, 'week'):
                        current_week = matchup.week
                    
                    # Parse my team's stats
                    print(f"🔍 My team has team_stats: {hasattr(my_matchup_team, 'team_stats')}")
                    if hasattr(my_matchup_team, 'team_stats'):
                        stats_obj = my_matchup_team.team_stats
                        print(f"🔍 Stats obj has stats: {hasattr(stats_obj, 'stats')}")
                        if hasattr(stats_obj, 'stats'):
                            print(f"🔍 Number of stats: {len(list(stats_obj.stats)) if hasattr(stats_obj.stats, '__len__') else '?'}")
                            for stat in stats_obj.stats:
                                try:
                                    # Different possible structures
                                    stat_id = None
                                    value = None
                                    
                                    if hasattr(stat, 'stat_id'):
                                        stat_id = str(stat.stat_id)
                                        value = stat.value if hasattr(stat, 'value') else None
                                    elif hasattr(stat, 'stat') and hasattr(stat.stat, 'stat_id'):
                                        stat_id = str(stat.stat.stat_id)
                                        value = stat.value if hasattr(stat, 'value') else None
                                    
                                    if stat_id in stat_map and value is not None:
                                        my_live_stats[stat_map[stat_id]] = float(value)
                                except Exception as se:
                                    continue
                    
                    # Parse opponent's stats
                    if hasattr(opp_matchup_team, 'team_stats'):
                        stats_obj = opp_matchup_team.team_stats
                        if hasattr(stats_obj, 'stats'):
                            for stat in stats_obj.stats:
                                try:
                                    stat_id = None
                                    value = None
                                    
                                    if hasattr(stat, 'stat_id'):
                                        stat_id = str(stat.stat_id)
                                        value = stat.value if hasattr(stat, 'value') else None
                                    elif hasattr(stat, 'stat') and hasattr(stat.stat, 'stat_id'):
                                        stat_id = str(stat.stat.stat_id)
                                        value = stat.value if hasattr(stat, 'value') else None
                                    
                                    if stat_id in stat_map and value is not None:
                                        opp_live_stats[stat_map[stat_id]] = float(value)
                                except Exception as se:
                                    continue
                    
                    print(f"✅ Found matchup stats - My: {len(my_live_stats)} cats, Opp: {len(opp_live_stats)} cats")
                    break
        
        # Fallback: use first opponent that's not my team
        if opponent_team is None:
            for team in teams:
                if team.team_id != my_team.team_id:
                    opponent_team = team
                    break
        
        # Get rosters
        my_players = [p.name.full for p in my_team.players() if hasattr(p, 'name') and hasattr(p.name, 'full')]
        opp_players = [p.name.full for p in opponent_team.players() if hasattr(p, 'name') and hasattr(p.name, 'full')]
        
        # Calculate totals
        my_totals = calculate_team_totals(projections_df, my_players)
        opp_totals = calculate_team_totals(projections_df, opp_players)
        
        # Use the stats we already parsed (they're already dicts)
        my_live = my_live_stats if my_live_stats else {}
        opp_live = opp_live_stats if opp_live_stats else {}
        
        # Get detailed category breakdown with decimal scores
        categories = ['PTS', 'REB', 'AST', 'STL', 'BLK', '3PM', 'FG%', 'FT%', 'TO']
        category_results = []
        
        for cat in categories:
            if cat not in my_totals or cat not in opp_totals:
                continue
            
            # Projected values
            my_proj = my_totals[cat]
            opp_proj = opp_totals[cat]
            
            # Live values (if available)
            my_actual = my_live.get(cat, None)
            opp_actual = opp_live.get(cat, None)
            
            # Use actual if available, otherwise projected
            my_val = my_actual if my_actual is not None else my_proj
            opp_val = opp_actual if opp_actual is not None else opp_proj
            
            # Calculate decimal win for this category
            if cat == 'TO':
                # Lower is better for TO
                my_val_adj = opp_val
                opp_val_adj = my_val
            else:
                my_val_adj = my_val
                opp_val_adj = opp_val
            
            if my_val_adj == opp_val_adj:
                my_score = 0.5
                opp_score = 0.5
            else:
                total = abs(my_val_adj) + abs(opp_val_adj)
                if total > 0:
                    if my_val_adj > opp_val_adj:
                        margin = (my_val_adj - opp_val_adj) / total
                        my_score = 0.5 + (margin * 0.5)
                        opp_score = 1.0 - my_score
                    else:
                        margin = (opp_val_adj - my_val_adj) / total
                        opp_score = 0.5 + (margin * 0.5)
                        my_score = 1.0 - opp_score
                else:
                    my_score = 0.5
                    opp_score = 0.5
            
            category_results.append({
                'category': cat,
                'my_actual': round(my_actual, 2) if my_actual is not None else None,
                'my_projected': round(my_proj, 2),
                'opp_actual': round(opp_actual, 2) if opp_actual is not None else None,
                'opp_projected': round(opp_proj, 2),
                'my_score': round(my_score, 2),
                'opp_score': round(opp_score, 2)
            })
        
        # Calculate total
        total_my_score = sum(c['my_score'] for c in category_results)
        total_opp_score = sum(c['opp_score'] for c in category_results)
        
        return {
            'week': current_week,
            'my_team': {
                'name': my_team.name,
                'manager': my_team.manager.nickname if hasattr(my_team.manager, 'nickname') else 'You'
            },
            'opponent': {
                'name': opponent_team.name,
                'manager': opponent_team.manager.nickname if hasattr(opponent_team.manager, 'nickname') else 'Opponent'
            },
            'categories': category_results,
            'total_score': {
                'my_score': round(total_my_score, 1),
                'opp_score': round(total_opp_score, 1)
            },
            'has_live_stats': my_live_stats is not None or opp_live_stats is not None
        }
    except Exception as e:
        print(f"⚠️  Error in get_current_matchup: {e}")
        import traceback
        traceback.print_exc()
        return {'error': str(e)}

def get_free_agents(league_id, projections_df, limit=50):
    """Get top free agents ranked by z-score value."""
    try:
        ctx = Context()
        league = League(ctx, league_id)
        
        # Get all rostered players
        rostered_players = set()
        rostered_names = []
        unmatched_players = []
        
        for team in league.teams():
            for player in team.players():
                if hasattr(player, 'name') and hasattr(player.name, 'full'):
                    player_name = player.name.full
                    normalized = normalize_name(player_name)
                    rostered_players.add(normalized)
                    rostered_names.append(player_name)
                    
                    # Check if this player exists in projections
                    exact_match = projections_df[projections_df['Name'].apply(normalize_name) == normalized]
                    if len(exact_match) == 0:
                        # Try nickname mapping
                        fuzzy = match_player(player_name, projections_df)
                        if fuzzy is None:
                            unmatched_players.append(player_name)
        
        print(f"Found {len(rostered_players)} rostered players")
        if unmatched_players:
            print(f"⚠️  {len(unmatched_players)} unmatched rostered players: {unmatched_players}")
        
        # Filter projections to unrostered players
        projections_copy = projections_df.copy()
        projections_copy['normalized_name'] = projections_copy['Name'].apply(normalize_name)
        available = projections_copy[~projections_copy['normalized_name'].isin(rostered_players)].copy()
        
        # Debug: Check if OG Anunoby is in available
        og_check = available[available['Name'].str.contains('nunoby', case=False, na=False)]
        if len(og_check) > 0:
            print(f"🔍 Found OG in available: {og_check['Name'].tolist()}")
        
        # Debug: Check if OG is in rostered
        og_rostered = [name for name in rostered_names if 'nunoby' in name.lower()]
        if og_rostered:
            print(f"🔍 OG in rostered: {og_rostered}")
            print(f"🔍 OG normalized: {[normalize_name(n) for n in og_rostered]}")
        
        print(f"Found {len(available)} available players")
        
        # Calculate total z-score value
        z_cols = ['PTS_z', 'REB_z', 'AST_z', 'STL_z', 'BLK_z', '3PM_z', 'FG%_z', 'FT%_z', 'TO_z']
        available['total_value'] = available[z_cols].fillna(0).sum(axis=1)
        
        # Sort by value and get top players
        top_fa = available.nlargest(limit, 'total_value')
        
        free_agents = []
        for _, player in top_fa.iterrows():
            free_agents.append({
                'name': player['Name'],
                'team': player['Team'],
                'position': player['Pos'],
                'games': int(player['g']) if pd.notna(player['g']) else 0,
                'value': round(player['total_value'], 2),
                'pts': round(player['p/g'], 1) if pd.notna(player['p/g']) else 0,
                'reb': round(player['r/g'], 1) if pd.notna(player['r/g']) else 0,
                'ast': round(player['a/g'], 1) if pd.notna(player['a/g']) else 0,
                'stl': round(player['s/g'], 1) if pd.notna(player['s/g']) else 0,
                'blk': round(player['b/g'], 1) if pd.notna(player['b/g']) else 0,
                'fg_pct': round(player['fg%'], 3) if pd.notna(player['fg%']) else 0,
                'ft_pct': round(player['ft%'], 3) if pd.notna(player['ft%']) else 0,
            })
        
        return free_agents
    except Exception as e:
        print(f"⚠️  Error in get_free_agents: {e}")
        import traceback
        traceback.print_exc()
        return []

def get_my_team_analysis(league_id, projections_df):
    """Get detailed player-by-player analysis for my team."""
    ctx = Context()
    league = League(ctx, league_id)
    
    # Find my team
    my_team = None
    for team in league.teams():
        if hasattr(team, 'is_owned_by_current_login') and team.is_owned_by_current_login:
            my_team = team
            break
    
    if not my_team:
        return {'error': 'Could not find your team'}
    
    # Get roster with z-scores
    players = []
    for player in my_team.players():
        if not (hasattr(player, 'name') and hasattr(player.name, 'full')):
            continue
        
        player_name = player.name.full
        
        # Find in projections
        matched = match_player(player_name, projections_df)
        if matched is None:
            continue
        
        z_cols = ['PTS_z', 'REB_z', 'AST_z', 'STL_z', 'BLK_z', '3PM_z', 'FG%_z', 'FT%_z', 'TO_z']
        z_scores = {}
        for col in z_cols:
            cat = col.replace('_z', '')
            z_scores[cat] = round(matched[col], 2) if pd.notna(matched[col]) else 0
        
        total_value = sum(z_scores.values())
        
        players.append({
            'name': player_name,
            'team': str(matched['Team']) if pd.notna(matched['Team']) else '',
            'position': str(matched['Pos']) if pd.notna(matched['Pos']) else '',
            'games': int(matched['g']) if pd.notna(matched['g']) else 0,
            'mpg': float(round(matched['m/g'], 1)) if 'm/g' in matched and pd.notna(matched['m/g']) else 0,
            'pts': float(round(matched['p/g'], 1)) if 'p/g' in matched and pd.notna(matched['p/g']) else 0,
            'reb': float(round(matched['r/g'], 1)) if 'r/g' in matched and pd.notna(matched['r/g']) else 0,
            'ast': float(round(matched['a/g'], 1)) if 'a/g' in matched and pd.notna(matched['a/g']) else 0,
            'stl': float(round(matched['s/g'], 1)) if 's/g' in matched and pd.notna(matched['s/g']) else 0,
            'blk': float(round(matched['b/g'], 1)) if 'b/g' in matched and pd.notna(matched['b/g']) else 0,
            'tpm': float(round(matched['3/g'], 1)) if '3/g' in matched and pd.notna(matched['3/g']) else 0,
            'fg_pct': float(round(matched['fg%'], 3)) if 'fg%' in matched and pd.notna(matched['fg%']) else 0,
            'ft_pct': float(round(matched['ft%'], 3)) if 'ft%' in matched and pd.notna(matched['ft%']) else 0,
            'to': float(round(matched['to/g'], 1)) if 'to/g' in matched and pd.notna(matched['to/g']) else 0,
            'z_scores': z_scores,
            'total_value': round(total_value, 2)
        })
    
    # Sort by total value
    players.sort(key=lambda x: x['total_value'], reverse=True)
    
    return {
        'team_name': my_team.name,
        'players': players
    }

def get_team_z_scores(league_id, projections_df):
    """Calculate z-score analysis for all teams in the league."""
    from analytics import calculate_team_totals, simulate_matchup
    
    ctx = Context()
    league = League(ctx, league_id)
    
    team_analysis = []
    
    for team in league.teams():
        # Get roster
        player_names = []
        for player in team.players():
            if hasattr(player, 'name') and hasattr(player.name, 'full'):
                player_names.append(player.name.full)
        
        # Calculate team totals
        totals = calculate_team_totals(projections_df, player_names)
        
        # Get z-scores for each category
        team_data = {
            'team_name': team.name,
            'manager': team.manager.nickname if hasattr(team.manager, 'nickname') else 'Unknown',
            'totals': totals,
            'z_scores': {},
            'wins': 0,
            'losses': 0,
            'ties': 0
        }
        
        team_analysis.append(team_data)
    
    # Calculate z-scores across all teams
    if team_analysis:
        categories = ['PTS', 'REB', 'AST', 'STL', 'BLK', '3PM', 'FG%', 'FT%', 'TO']
        for cat in categories:
            values = [t['totals'][cat] for t in team_analysis if cat in t['totals']]
            if values:
                mean = sum(values) / len(values)
                std = (sum((x - mean) ** 2 for x in values) / len(values)) ** 0.5
                
                for team in team_analysis:
                    if cat in team['totals'] and std > 0:
                        z = (team['totals'][cat] - mean) / std
                        # Flip sign for TO (lower is better)
                        if cat == 'TO':
                            z = -z
                        team['z_scores'][cat] = round(z, 2)
                    else:
                        team['z_scores'][cat] = 0
    
    # Simulate all matchups to calculate win percentage (using decimal scoring)
    for i, team1 in enumerate(team_analysis):
        total_wins = 0.0
        total_losses = 0.0
        total_ties = 0.0
        
        for j, team2 in enumerate(team_analysis):
            if i != j:
                t1_wins, t2_wins, ties = simulate_matchup(team1['totals'], team2['totals'], use_decimal=True)
                total_wins += t1_wins
                total_losses += t2_wins
                total_ties += ties
        
        team1['wins'] = round(total_wins, 1)
        team1['losses'] = round(total_losses, 1)
        team1['ties'] = round(total_ties, 1)
    
    # Calculate win percentage
    for team in team_analysis:
        total_games = team['wins'] + team['losses'] + team['ties']
        if total_games > 0:
            team['win_pct'] = round((team['wins'] + 0.5 * team['ties']) / total_games, 3)
        else:
            team['win_pct'] = 0
    
    # Sort by win percentage
    team_analysis.sort(key=lambda x: x['win_pct'], reverse=True)
    
    return team_analysis
