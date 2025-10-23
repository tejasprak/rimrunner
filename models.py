"""
Database models for RimRunner user management
"""
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from datetime import datetime

db = SQLAlchemy()

class User(UserMixin, db.Model):
    """User account model"""
    __tablename__ = 'users'
    
    id = db.Column(db.Integer, primary_key=True)
    
    # Google OAuth
    google_id = db.Column(db.String(255), unique=True, nullable=False, index=True)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    name = db.Column(db.String(255))
    picture = db.Column(db.String(500))
    
    # Yahoo OAuth tokens
    yahoo_access_token = db.Column(db.Text)
    yahoo_refresh_token = db.Column(db.Text)
    yahoo_token_expires = db.Column(db.DateTime)
    yahoo_connected = db.Column(db.Boolean, default=False)
    
    # Timestamps
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    last_login = db.Column(db.DateTime)
    last_sync = db.Column(db.DateTime)
    
    # User preferences
    hidden_leagues = db.Column(db.Text)  # Comma-separated league IDs
    
    # Relationships
    leagues = db.relationship('League', backref='user', lazy=True, cascade='all, delete-orphan')
    
    def get_hidden_leagues(self):
        """Get list of hidden league IDs"""
        if not self.hidden_leagues:
            return []
        return [l.strip() for l in self.hidden_leagues.split(',') if l.strip()]
    
    def set_hidden_leagues(self, league_ids):
        """Set hidden league IDs"""
        self.hidden_leagues = ','.join(league_ids) if league_ids else ''
    
    def __repr__(self):
        return f'<User {self.email}>'


class League(db.Model):
    """Cached league data"""
    __tablename__ = 'leagues'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    
    # League info
    league_id = db.Column(db.String(100), nullable=False, index=True)
    league_name = db.Column(db.String(255))
    my_team_name = db.Column(db.String(255))
    my_team_record = db.Column(db.String(50))
    
    # Cached data (JSON)
    standings = db.Column(db.Text)  # JSON
    team_projections = db.Column(db.Text)  # JSON
    roster = db.Column(db.Text)  # JSON
    transactions = db.Column(db.Text)  # JSON
    matchup = db.Column(db.Text)  # JSON
    free_agents = db.Column(db.Text)  # JSON
    
    # Timestamps
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def __repr__(self):
        return f'<League {self.league_name}>'
