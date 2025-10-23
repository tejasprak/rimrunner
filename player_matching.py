import unicodedata

def normalize_name(name):
    """Normalize name by removing accents and special characters."""
    # Remove accents
    name = unicodedata.normalize('NFD', name)
    name = ''.join(char for char in name if unicodedata.category(char) != 'Mn')
    # Convert to lowercase and remove extra spaces
    name = ' '.join(name.lower().split())
    # Remove common suffixes (but keep dots in initials like O.G.)
    for suffix in [' iii', ' ii', ' jr.', ' jr', ' sr.', ' sr']:
        if name.endswith(suffix):
            name = name[:-len(suffix)].strip()
    return name

def match_player(yahoo_name, projections_df, threshold=0.85):
    """Find best matching player using exact match with manual nickname mappings."""
    # Manual mappings for common nickname variations
    NICKNAME_MAP = {
        'alex sarr': 'alexandre sarr',
        'alexandre sarr': 'alexandre sarr',
        'nic claxton': 'nicolas claxton',
        'nicolas claxton': 'nicolas claxton',
        'cameron johnson': 'cam johnson',
        'cam johnson': 'cam johnson',
        'og anunoby': 'og anunoby',
        'o.g. anunoby': 'og anunoby',
        'anunoby': 'og anunoby',
        'anunoby, og': 'og anunoby',
        'kcp': 'kentavious caldwell-pope',
        'kentavious caldwell-pope': 'kentavious caldwell-pope',
        'cj mccollum': 'c.j. mccollum',
        'c.j. mccollum': 'c.j. mccollum',
        'herbert jones': 'herb jones',
        'herb jones': 'herb jones',
        'rj barrett': 'r.j. barrett',
        'r.j. barrett': 'r.j. barrett',
        'aj green': 'a.j. green',
        'a.j. green': 'a.j. green',
        'pj washington': 'p.j. washington',
        'p.j. washington': 'p.j. washington',
        'tj mcconnell': 't.j. mcconnell',
        't.j. mcconnell': 't.j. mcconnell',
        'jj redick': 'j.j. redick',
        'j.j. redick': 'j.j. redick',
        'mo bamba': 'mohamed bamba',
        'mohamed bamba': 'mohamed bamba',
        'bol bol': 'bol bol',
        'jaren jackson': 'jaren jackson jr.',
        'jaren jackson jr': 'jaren jackson jr.',
        'jaren jackson jr.': 'jaren jackson jr.',
        'wendell carter': 'wendell carter jr.',
        'wendell carter jr': 'wendell carter jr.',
        'wendell carter jr.': 'wendell carter jr.',
        'gary trent': 'gary trent jr.',
        'gary trent jr': 'gary trent jr.',
        'gary trent jr.': 'gary trent jr.',
        'kelly oubre': 'kelly oubre jr.',
        'kelly oubre jr': 'kelly oubre jr.',
        'kelly oubre jr.': 'kelly oubre jr.',
        'derrick jones': 'derrick jones jr.',
        'derrick jones jr': 'derrick jones jr.',
        'derrick jones jr.': 'derrick jones jr.',
        'tim hardaway': 'tim hardaway jr.',
        'tim hardaway jr': 'tim hardaway jr.',
        'tim hardaway jr.': 'tim hardaway jr.',
        'otto porter': 'otto porter jr.',
        'otto porter jr': 'otto porter jr.',
        'otto porter jr.': 'otto porter jr.',
        'marvin bagley': 'marvin bagley iii',
        'marvin bagley iii': 'marvin bagley iii',
    }
    
    normalized_yahoo = normalize_name(yahoo_name)
    
    # Check manual mappings first
    if normalized_yahoo in NICKNAME_MAP:
        mapped_name = NICKNAME_MAP[normalized_yahoo]
        name_col = 'Name' if 'Name' in projections_df.columns else 'full_name'
        exact_match = projections_df[projections_df[name_col].apply(normalize_name) == mapped_name]
        if len(exact_match) > 0:
            return exact_match.iloc[0]
    
    # Try exact match
    name_col = 'Name' if 'Name' in projections_df.columns else 'full_name'
    exact_match = projections_df[projections_df[name_col].apply(normalize_name) == normalized_yahoo]
    if len(exact_match) > 0:
        return exact_match.iloc[0]
    
    # No match found - don't do fuzzy matching
    print(f"⚠️  No exact match for '{yahoo_name}' - add to NICKNAME_MAP if needed")
    return None


