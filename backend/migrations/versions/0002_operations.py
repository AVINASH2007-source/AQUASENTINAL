"""Operational relational schema and PostGIS spatial indexes."""
from alembic import op

from app.persistence.schema_v1 import SCHEMA, SPATIAL, TABLES

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    ddl = SCHEMA.replace(" REAL", " DOUBLE PRECISION")
    for field in ("created_at", "recorded_at", "observed_at", "issued_at", "valid_at", "updated_at"):
        ddl = ddl.replace(field + " TEXT NOT NULL", field + " TIMESTAMPTZ NOT NULL")
    for statement in (ddl + SPATIAL).split(";"):
        if statement.strip():
            op.execute(statement)


def downgrade():
    for table in TABLES:
        op.drop_table(table)
