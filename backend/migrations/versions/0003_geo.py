"""Location freshness and geospatial distance indexes."""
from alembic import op
from app.geo.schema import SCHEMA

revision="0003"
down_revision="0002"
branch_labels=None
depends_on=None


def upgrade():
    op.execute(SCHEMA.replace("recorded_at TEXT","recorded_at TIMESTAMPTZ"))
    op.execute("CREATE INDEX rescue_teams_geography_gist ON rescue_teams USING gist((location::geography))")


def downgrade():
    op.execute("DROP INDEX rescue_teams_geography_gist")
    op.drop_table("team_location_times")
