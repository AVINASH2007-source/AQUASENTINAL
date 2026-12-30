"""Portable SQL schema for ML flood risk assessment prediction history."""

SCHEMA = """
CREATE TABLE IF NOT EXISTS risk_assessments (
 id TEXT PRIMARY KEY,
 zone_id TEXT NOT NULL REFERENCES risk_zones(id),
 model_version TEXT NOT NULL,
 model_name TEXT NOT NULL,
 data_provenance TEXT NOT NULL,
 is_validated INTEGER NOT NULL DEFAULT 0 CHECK(is_validated IN (0,1)),
 is_synthetic_input INTEGER NOT NULL DEFAULT 0 CHECK(is_synthetic_input IN (0,1)),
 risk_band TEXT NOT NULL CHECK(risk_band IN ('Low','Moderate','High','Critical')),
 risk_score REAL NOT NULL CHECK(risk_score>=0 AND risk_score<=1),
 confidence REAL NOT NULL CHECK(confidence>=0 AND confidence<=1),
 probabilities_json TEXT NOT NULL,
 top_drivers_json TEXT NOT NULL,
 rainfall_summary_json TEXT NOT NULL,
 water_trend_json TEXT NOT NULL,
 terrain_summary_json TEXT NOT NULL,
 input_completeness REAL NOT NULL CHECK(input_completeness>=0 AND input_completeness<=1),
 warnings_json TEXT NOT NULL,
 assessed_at TEXT NOT NULL,
 actor_id TEXT REFERENCES accounts(id)
);
CREATE INDEX IF NOT EXISTS risk_assessments_zone_time_idx ON risk_assessments(zone_id, assessed_at);
"""
