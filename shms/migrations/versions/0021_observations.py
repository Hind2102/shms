"""Add description evidence and case classifications. Historical hazard codes remain untouched."""

import sqlalchemy as sa
from alembic import op

revision = "0021_observations"
down_revision = "0020_work_controls"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "description_runs",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("draft_id", sa.Integer, sa.ForeignKey("hazards.id"), nullable=False),
        sa.Column("actor_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("model", sa.String(160), nullable=False),
        sa.Column("prompt_version", sa.String(60), nullable=False),
        sa.Column("taxonomy_version", sa.String(60), nullable=False),
        sa.Column("description", sa.Text, nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("observations", sa.JSON, nullable=False),
    )
    op.create_index("ix_description_runs_draft_id", "description_runs", ["draft_id"])
    op.create_table(
        "observation_submissions",
        sa.Column("draft_id", sa.Integer, sa.ForeignKey("hazards.id"), primary_key=True),
        sa.Column("actor_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("confirmed_at", sa.DateTime, nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("description", sa.Text, nullable=False),
        sa.Column("decisions", sa.JSON, nullable=False),
        sa.Column("case_ids", sa.JSON, nullable=False),
    )
    op.create_table(
        "case_classifications",
        sa.Column("hazard_id", sa.Integer, sa.ForeignKey("hazards.id"), primary_key=True),
        sa.Column("submission_id", sa.Integer, sa.ForeignKey("observation_submissions.draft_id"), nullable=False),
        sa.Column("taxonomy_version", sa.String(60), nullable=False),
        sa.Column("group_code", sa.String(12), nullable=False),
        sa.Column("category", sa.String(50), nullable=False),
        sa.Column("subtype", sa.String(50)),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("tags", sa.JSON, nullable=False),
        sa.Column("sources", sa.JSON, nullable=False),
        sa.CheckConstraint("group_code IN ('act','condition')", name="ck_classification_group"),
    )
    op.create_index("ix_case_classifications_submission_id", "case_classifications", ["submission_id"])


def downgrade():
    op.drop_table("case_classifications")
    op.drop_table("observation_submissions")
    op.drop_table("description_runs")
