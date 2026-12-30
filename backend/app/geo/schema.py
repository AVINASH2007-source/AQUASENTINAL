SCHEMA = """
CREATE TABLE IF NOT EXISTS team_location_times(
 team_id TEXT PRIMARY KEY REFERENCES rescue_teams(id),
 recorded_at TEXT NOT NULL
)
"""
