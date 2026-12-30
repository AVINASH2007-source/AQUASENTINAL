"""Persist only the existing starter entities. No simulated team seeds."""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis")
    op.execute("""
        CREATE TABLE teams (
            id SERIAL PRIMARY KEY, name VARCHAR NOT NULL UNIQUE,
            lat DOUBLE PRECISION NOT NULL, lon DOUBLE PRECISION NOT NULL,
            has_boat INTEGER NOT NULL DEFAULT 0, available INTEGER NOT NULL DEFAULT 1,
            CHECK (lat BETWEEN -90 AND 90 AND lon BETWEEN -180 AND 180),
            CHECK (available IN (0,1) AND has_boat IN (0,1))
        )
    """)
    op.execute("""
        CREATE TABLE incidents (
            id SERIAL PRIMARY KEY, client_id VARCHAR NOT NULL UNIQUE,
            text VARCHAR NOT NULL, lat DOUBLE PRECISION, lon DOUBLE PRECISION,
            people INTEGER, vulnerable INTEGER NOT NULL DEFAULT 0,
            needs_boat INTEGER NOT NULL DEFAULT 0, priority INTEGER NOT NULL DEFAULT 0,
            status VARCHAR NOT NULL DEFAULT 'new',
            team_id INTEGER REFERENCES teams(id) DEFERRABLE INITIALLY DEFERRED,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CHECK ((lat IS NULL) = (lon IS NULL) AND lat BETWEEN -90 AND 90
                   AND lon BETWEEN -180 AND 180)
        )
    """)
    for table in ("incidents", "teams"):
        op.execute(f"CREATE INDEX {table}_point_gist ON {table} USING gist "
                   "(ST_SetSRID(ST_MakePoint(lon,lat),4326)) WHERE lat IS NOT NULL")


def downgrade():
    op.drop_table("incidents")
    op.drop_table("teams")
    # The extension may be shared by other applications.
