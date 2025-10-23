# 🏀 RimRunner

**RimRunner** is a powerful fantasy basketball analytics dashboard that combines Yahoo Fantasy Sports data with custom projections to give you a competitive edge in your leagues.

## Features

- **Multi-League Support**: View and analyze all your Yahoo Fantasy Basketball leagues in one place
- **Advanced Analytics**: Z-score based player and team analysis using custom projections
- **Live Matchup Tracking**: Real-time matchup scores with projected vs actual stats
- **Team Projections**: See how your team stacks up against the competition across all categories
- **Roster Analysis**: Detailed player-by-player breakdown with sortable stats and z-scores
- **Transaction History**: Track all league transactions with filtering options
- **Dark/Light Mode**: Toggle between themes for comfortable viewing
- **Responsive Design**: Works seamlessly on desktop and mobile devices

## Installation

### Prerequisites

- Python 3.8+
- Yahoo Fantasy Sports account with active basketball leagues
- Projections file (Excel or CSV format)

### Setup

1. **Clone the repository**
   ```bash
   git clone https://github.com/yourusername/rimrunner.git
   cd rimrunner
   ```

2. **Create a virtual environment**
   ```bash
   python -m venv .venv
   source .venv/bin/activate  # On Windows: .venv\Scripts\activate
   ```

3. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

4. **Configure Yahoo API (Administrator Only - One-Time Setup)**
   
   RimRunner needs to be registered as a Yahoo App. This is done once by the administrator:
   
   a. Go to [Yahoo Developer Network](https://developer.yahoo.com/apps/)
   
   b. Click "Create an App" and fill in:
      - Application Name: `RimRunner`
      - Application Type: `Web Application`
      - Redirect URI: `https://localhost:8000/callback`
      - API Permissions: `Fantasy Sports (Read)`
   
   c. Copy your Client ID and Client Secret
   
   d. Configure credentials using one of these methods:
   
   **Option A:** Create a `.env` file in the project root:
   ```
   YAHOO_CLIENT_ID=your_client_id
   YAHOO_CLIENT_SECRET=your_client_secret
   ```
   
   **Option B:** Create a `config.json` file in the project root:
   ```json
   {
     "client_id": "your_client_id",
     "client_secret": "your_client_secret"
   }
   ```
   
   **Option C:** Set environment variables:
   ```bash
   export YAHOO_CLIENT_ID=your_client_id
   export YAHOO_CLIENT_SECRET=your_client_secret
   ```

5. **Add Projections**
   
   Place your projections file as `projections.xls` (or `.csv`) in the project root.
   
   **Required columns:**
   - Name (player name)
   - Games (projected games)
   - MPG (minutes per game)
   - PTS, REB, AST, STL, BLK, 3PM (per-game stats)
   - FG%, FT% (percentages)
   - TO (turnovers per game)

   You can also set a custom filename via environment variable:
   ```bash
   export PROJECTIONS_FILE=my_projections.csv
   ```

6. **Run the application**
   ```bash
   python app.py
   ```

7. **Access the app**
   
   a. Open your browser to `https://localhost:8000`
   
   b. Accept the self-signed certificate warning (click "Advanced" → "Proceed to localhost")
   
   c. Click "Sign in with Yahoo" to authorize RimRunner to access your leagues
   
   d. Start analyzing! 🏀

### For Users

Once RimRunner is configured by an administrator, you just need to:
1. Access the app URL
2. Click "Sign in with Yahoo"
3. Authorize RimRunner to access your fantasy leagues
4. You're ready to go!

## Project Structure

```
rimrunner/
├── app.py                      # Flask application
├── yahoo_api.py                # Yahoo API integration
├── yahoo_api_team_analysis.py  # Team analysis logic
├── data_loader.py              # Projections data loading
├── player_matching.py          # Player name matching & normalization
├── analytics.py                # Z-score analytics
├── requirements.txt            # Python dependencies
├── templates/
│   └── index.html              # Main dashboard template
└── README.md                   # This file
```

## Usage

### Viewing Leagues

- All your leagues are displayed as cards on the main page
- Click any league card to view detailed analysis

### Team Projections

- View z-score analysis for all teams in your league
- Click column headers to sort by different categories
- Color-coded cells show strengths (green) and weaknesses (red)

### Roster Analysis

- See your team's players with detailed stats
- Toggle between z-scores and actual stats
- Sort by any column to identify top performers

### Matchup Tracking

- View current week's matchup with live or projected stats
- See category-by-category breakdown
- Track your winning/losing categories

## Technologies Used

- **Backend**: Flask, Python
- **Frontend**: Tailwind CSS, Vanilla JavaScript
- **APIs**: Yahoo Fantasy Sports API
- **Data Processing**: Pandas, NumPy

## Contributing

Contributions are welcome! Please feel free to submit a Pull Request.

1. Fork the repository
2. Create your feature branch (`git checkout -b feature/AmazingFeature`)
3. Commit your changes (`git commit -m 'Add some AmazingFeature'`)
4. Push to the branch (`git push origin feature/AmazingFeature`)
5. Open a Pull Request

## License

This project is licensed under the MIT License - see the LICENSE file for details.

## Acknowledgments

- [Yahoo Fantasy Sports API](https://developer.yahoo.com/fantasysports/)
- [Tailwind CSS](https://tailwindcss.com/) for styling

## Support

If you encounter any issues or have questions, please open an issue on GitHub.

---

**RimRunner** - Run the rim with data-driven decisions! 🏀📊
