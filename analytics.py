"""
Advanced analytics using z-scores and H2H simulation
"""
import pandas as pd

CATEGORIES = ['PTS', 'REB', 'AST', 'STL', 'BLK', '3PM', 'FG%', 'FT%', 'TO']

def calculate_player_value(player_row, weights=None):
    """
    Calculate player value using z-scores.
    
    Args:
        player_row: DataFrame row with z-score columns
        weights: Optional dict of category weights
    
    Returns:
        float: Total value score
    """
    if weights is None:
        weights = {cat: 1.0 for cat in CATEGORIES}
    
    z_cols = ['PTS_z', 'REB_z', 'AST_z', 'STL_z', 'BLK_z', '3PM_z', 'FG%_z', 'FT%_z', 'TO_z']
    
    total_value = 0
    for cat, z_col in zip(CATEGORIES, z_cols):
        if z_col in player_row and pd.notna(player_row[z_col]):
            total_value += player_row[z_col] * weights.get(cat, 1.0)
    
    return total_value

def simulate_matchup(team1_stats, team2_stats, use_decimal=True):
    """
    Simulate H2H matchup between two teams.
    
    Args:
        team1_stats: Dict of category totals for team 1
        team2_stats: Dict of category totals for team 2
        use_decimal: If True, use fractional wins based on margin
    
    Returns:
        tuple: (team1_wins, team2_wins, ties)
    """
    team1_wins = 0.0
    team2_wins = 0.0
    ties = 0.0
    
    for cat in CATEGORIES:
        if cat not in team1_stats or cat not in team2_stats:
            continue
        
        val1 = team1_stats[cat]
        val2 = team2_stats[cat]
        
        if val1 == val2:
            ties += 1.0
            continue
        
        # TO is lower is better
        if cat == 'TO':
            val1, val2 = val2, val1  # Flip for TO
        
        if use_decimal:
            # Calculate fractional win based on margin
            # The further ahead you are, the closer to 1.0 you get
            total = abs(val1) + abs(val2)
            if total > 0:
                if val1 > val2:
                    # Team 1 wins - calculate margin
                    margin = (val1 - val2) / total
                    # Scale: 0.5 (barely winning) to 1.0 (dominating)
                    team1_win = 0.5 + (margin * 0.5)
                    team1_wins += team1_win
                    team2_wins += (1.0 - team1_win)
                else:
                    # Team 2 wins
                    margin = (val2 - val1) / total
                    team2_win = 0.5 + (margin * 0.5)
                    team2_wins += team2_win
                    team1_wins += (1.0 - team2_win)
        else:
            # Binary scoring
            if val1 > val2:
                team1_wins += 1.0
            else:
                team2_wins += 1.0
    
    return team1_wins, team2_wins, ties

def calculate_team_totals(projections_df, player_names):
    """
    Calculate team totals from player projections.
    
    Args:
        projections_df: DataFrame with projections
        player_names: List of player names
    
    Returns:
        dict: Category totals
    """
    from player_matching import normalize_name, match_player
    
    matched_players = []
    for player_name in player_names:
        normalized = normalize_name(player_name)
        exact_match = projections_df[projections_df['Name'].apply(normalize_name) == normalized]
        
        if len(exact_match) > 0:
            matched_players.append(exact_match.iloc[0])
        else:
            fuzzy = match_player(player_name, projections_df)
            if fuzzy is not None:
                matched_players.append(fuzzy)
    
    if not matched_players:
        return {cat: 0 for cat in CATEGORIES}
    
    team_df = pd.DataFrame(matched_players)
    
    totals = {
        'PTS': team_df['PTS'].sum(),
        'REB': team_df['REB'].sum(),
        'AST': team_df['AST'].sum(),
        'STL': team_df['STL'].sum(),
        'BLK': team_df['BLK'].sum(),
        '3PM': team_df['3PM'].sum(),
        'TO': team_df['TO'].sum(),
    }
    
    # Calculate percentages (volume-weighted)
    total_fga = team_df['FGA'].sum()
    total_fta = team_df['FTA'].sum()
    
    totals['FG%'] = (team_df['fg%'] * team_df['FGA']).sum() / total_fga if total_fga > 0 else 0
    totals['FT%'] = (team_df['ft%'] * team_df['FTA']).sum() / total_fta if total_fta > 0 else 0
    
    return totals
