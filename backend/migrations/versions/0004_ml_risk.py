"""ML flood risk assessment history table."""

from alembic import op

from app.persistence.risk_schema import SCHEMA

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for statement in SCHEMA.split(";"):
        stmt = statement.strip()
        if stmt:
            op.execute(stmt.replace("assessed_at TEXT", "assessed_at TIMESTAMPTZ"))


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS risk_assessments_zone_time_idx")
    op.drop_table("risk_assessments")
