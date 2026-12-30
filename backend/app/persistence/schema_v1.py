"""Versioned operational schema. Explicit SQL keeps the local test adapter portable."""

SCHEMA = """
CREATE TABLE risk_zones (
 id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE, south REAL NOT NULL, west REAL NOT NULL,
 north REAL NOT NULL, east REAL NOT NULL,
 CHECK(south >= -90 AND north <= 90 AND south < north),
 CHECK(west >= -180 AND east <= 180 AND west < east)
);
CREATE TABLE accounts (
 id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, name TEXT NOT NULL, password_hash TEXT NOT NULL,
 role TEXT NOT NULL CHECK(role IN ('citizen','officer','responder','admin')),
 active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
 area_id TEXT REFERENCES risk_zones(id), created_at TEXT NOT NULL
);
CREATE TABLE auth_sessions (
 token_hash TEXT PRIMARY KEY, account_id TEXT NOT NULL REFERENCES accounts(id), expires_at BIGINT NOT NULL
);
CREATE INDEX session_account_idx ON auth_sessions(account_id);
CREATE TABLE login_attempts (
 subject TEXT PRIMARY KEY, attempts INTEGER NOT NULL, window_end BIGINT NOT NULL
);
CREATE TABLE cases (
 id TEXT PRIMARY KEY, client_id TEXT NOT NULL UNIQUE, payload_hash TEXT NOT NULL,
 reporter_id TEXT REFERENCES accounts(id), zone_id TEXT REFERENCES risk_zones(id),
 description TEXT NOT NULL, landmark TEXT, lat REAL, lon REAL, people INTEGER CHECK(people > 0),
 emergency INTEGER NOT NULL CHECK(emergency IN (0,1)),
 needs_boat INTEGER NOT NULL DEFAULT 0 CHECK(needs_boat IN (0,1)),
 state TEXT NOT NULL CHECK(state IN ('received','review','assigned','in_progress','resolved','closed')),
 created_at TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1,
 CHECK((lat IS NULL)=(lon IS NULL) AND lat BETWEEN -90 AND 90 AND lon BETWEEN -180 AND 180)
);
CREATE INDEX case_state_idx ON cases(state, emergency, created_at);
CREATE TABLE observations (
 id TEXT PRIMARY KEY, zone_id TEXT NOT NULL REFERENCES risk_zones(id),
 kind TEXT NOT NULL CHECK(kind IN ('weather','rainfall','water_level')),
 value REAL NOT NULL, unit TEXT NOT NULL, source TEXT NOT NULL, observed_at TEXT NOT NULL,
 recorded_at TEXT NOT NULL, actor_id TEXT NOT NULL REFERENCES accounts(id),
 UNIQUE(zone_id,kind,source,observed_at)
);
CREATE INDEX obs_zone_time_idx ON observations(zone_id,kind,observed_at);
CREATE TABLE predictions (
 id TEXT PRIMARY KEY, zone_id TEXT NOT NULL REFERENCES risk_zones(id),
 issued_at TEXT NOT NULL, valid_at TEXT NOT NULL, depth_cm REAL NOT NULL CHECK(depth_cm>=0),
 band TEXT NOT NULL CHECK(band IN ('Low','Moderate','High','Unknown')),
 source TEXT NOT NULL, uncertainty TEXT NOT NULL, actor_id TEXT NOT NULL REFERENCES accounts(id),
 CHECK(valid_at>issued_at), UNIQUE(zone_id,source,issued_at,valid_at)
);
CREATE INDEX prediction_zone_time_idx ON predictions(zone_id,valid_at);
CREATE TABLE rescue_teams (
 id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE, lat REAL, lon REAL,
 has_boat INTEGER NOT NULL CHECK(has_boat IN (0,1)), active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
 CHECK((lat IS NULL)=(lon IS NULL) AND lat BETWEEN -90 AND 90 AND lon BETWEEN -180 AND 180)
);
CREATE TABLE team_members (
 account_id TEXT PRIMARY KEY REFERENCES accounts(id), team_id TEXT NOT NULL REFERENCES rescue_teams(id)
);
CREATE TABLE resources (
 id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE, quantity INTEGER NOT NULL CHECK(quantity>=0),
 reserved INTEGER NOT NULL DEFAULT 0 CHECK(reserved>=0 AND reserved<=quantity)
);
CREATE TABLE allocations (
 id TEXT PRIMARY KEY, case_id TEXT NOT NULL REFERENCES cases(id), team_id TEXT NOT NULL REFERENCES rescue_teams(id),
 officer_id TEXT NOT NULL REFERENCES accounts(id),
 state TEXT NOT NULL CHECK(state IN ('issued','acknowledged','en_route','on_scene','completed')),
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX open_case_allocation ON allocations(case_id) WHERE state<>'completed';
CREATE UNIQUE INDEX open_team_allocation ON allocations(team_id) WHERE state<>'completed';
CREATE TABLE reservations (
 allocation_id TEXT NOT NULL REFERENCES allocations(id), resource_id TEXT NOT NULL REFERENCES resources(id),
 quantity INTEGER NOT NULL CHECK(quantity>0), PRIMARY KEY(allocation_id,resource_id)
);
CREATE TABLE notifications (
 id TEXT PRIMARY KEY, zone_id TEXT REFERENCES risk_zones(id), recipient_id TEXT REFERENCES accounts(id),
 title TEXT NOT NULL, body TEXT NOT NULL, created_at TEXT NOT NULL, actor_id TEXT REFERENCES accounts(id)
);
CREATE TABLE notification_reads (
 notification_id TEXT NOT NULL REFERENCES notifications(id), account_id TEXT NOT NULL REFERENCES accounts(id),
 PRIMARY KEY(notification_id,account_id)
);
CREATE TABLE audit_events (
 id TEXT PRIMARY KEY, actor_id TEXT REFERENCES accounts(id), action TEXT NOT NULL,
 entity_id TEXT NOT NULL, created_at TEXT NOT NULL
);
"""

TABLES = ("audit_events", "notification_reads", "notifications", "reservations", "allocations",
          "resources", "team_members", "rescue_teams", "predictions", "observations",
          "cases", "login_attempts", "auth_sessions", "accounts", "risk_zones")
SPATIAL = """
ALTER TABLE risk_zones ADD COLUMN boundary geometry(Polygon,4326)
 GENERATED ALWAYS AS (ST_MakeEnvelope(west,south,east,north,4326)) STORED;
CREATE INDEX risk_zones_boundary_gist ON risk_zones USING gist(boundary);
ALTER TABLE cases ADD COLUMN location geometry(Point,4326)
 GENERATED ALWAYS AS (ST_SetSRID(ST_MakePoint(lon,lat),4326)) STORED;
CREATE INDEX cases_location_gist ON cases USING gist(location);
ALTER TABLE rescue_teams ADD COLUMN location geometry(Point,4326)
 GENERATED ALWAYS AS (ST_SetSRID(ST_MakePoint(lon,lat),4326)) STORED;
CREATE INDEX rescue_teams_location_gist ON rescue_teams USING gist(location);
"""

def initialize_sqlite(execute):
    for statement in SCHEMA.split(";"):
        statement = statement.strip()
        if statement:
            execute(statement.replace("CREATE TABLE ", "CREATE TABLE IF NOT EXISTS ", 1)
                    .replace("CREATE INDEX ", "CREATE INDEX IF NOT EXISTS ", 1)
                    .replace("CREATE UNIQUE INDEX ", "CREATE UNIQUE INDEX IF NOT EXISTS ", 1))
