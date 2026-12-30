"""Multi-agent execution history and HITL approval tables."""

from alembic import op

from app.persistence.agent_schema import SCHEMA

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for statement in SCHEMA.split(";"):
        stmt = statement.strip()
        if stmt:
            op.execute(
                stmt.replace("created_at TEXT", "created_at TIMESTAMPTZ")
                .replace("updated_at TEXT", "updated_at TIMESTAMPTZ")
                .replace("decided_at TEXT", "decided_at TIMESTAMPTZ")
                .replace("executed_at TEXT", "executed_at TIMESTAMPTZ")
            )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS agent_steps_run_idx")
    op.drop_table("agent_steps")
    op.execute("DROP INDEX IF EXISTS agent_runs_status_time_idx")
    op.drop_table("agent_runs")
