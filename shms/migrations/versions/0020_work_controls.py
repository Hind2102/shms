"""Track temporary-control reviews and permanent work without inventing historical decisions."""

import sqlalchemy as sa
from alembic import op

revision = "0020_work_controls"
down_revision = "0019_recurrence"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "temporary_controls",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("hazard_id", sa.Integer(), nullable=False),
        sa.Column("hazard_addressed", sa.Text(), nullable=False),
        sa.Column("measure", sa.Text(), nullable=False),
        sa.Column("implemented_by", sa.String(length=150), nullable=False),
        sa.Column("implemented_at", sa.DateTime(), nullable=False),
        sa.Column("recorder_id", sa.Integer(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(), nullable=False),
        sa.Column("residual_consequence", sa.Integer(), nullable=False),
        sa.Column("residual_likelihood", sa.Integer(), nullable=False),
        sa.Column("review_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("supersedes_id", sa.Integer(), nullable=True),
        sa.Column("replaced_at", sa.DateTime(), nullable=True),
        sa.Column("review_alerted_at", sa.DateTime(), nullable=True),
        sa.Column("expiry_alerted_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint(
            "implemented_at <= recorded_at AND recorded_at < review_at AND review_at <= expires_at",
            name="ck_temp_dates",
        ),
        sa.CheckConstraint(
            "residual_consequence BETWEEN 1 AND 5 AND residual_likelihood BETWEEN 1 AND 5", name="ck_temp_risk"
        ),
        sa.ForeignKeyConstraint(
            ["hazard_id"],
            ["hazards.id"],
        ),
        sa.ForeignKeyConstraint(
            ["recorder_id"],
            ["users.id"],
        ),
        sa.ForeignKeyConstraint(
            ["supersedes_id"],
            ["temporary_controls.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("supersedes_id"),
    )
    op.create_index(op.f("ix_temporary_controls_hazard_id"), "temporary_controls", ["hazard_id"], unique=False)
    op.create_table(
        "control_decisions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("control_id", sa.Integer(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("reviewer_id", sa.Integer(), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(), nullable=False),
        sa.Column("decision", sa.String(length=28), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("conditions", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "decision != 'accepted_with_conditions' OR length(trim(conditions)) > 0", name="ck_temp_conditions"
        ),
        sa.CheckConstraint(
            "decision IN ('accepted','accepted_with_conditions','rejected','needs_information')",
            name="ck_temp_decision",
        ),
        sa.ForeignKeyConstraint(
            ["control_id"],
            ["temporary_controls.id"],
        ),
        sa.ForeignKeyConstraint(
            ["reviewer_id"],
            ["users.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("control_id", "revision", name="uq_control_decision_revision"),
    )
    op.create_table(
        "permanent_actions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("hazard_id", sa.Integer(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("creator_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("owner_id", sa.Integer(), nullable=False),
        sa.Column("due_at", sa.DateTime(), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.Column("completed_by_id", sa.Integer(), nullable=True),
        sa.Column("evidence", sa.Text(), nullable=True),
        sa.Column("overdue_alerted_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint(
            "(completed_at IS NULL AND completed_by_id IS NULL AND evidence IS NULL) OR (completed_at IS NOT NULL AND completed_by_id IS NOT NULL AND evidence IS NOT NULL AND length(trim(evidence)) > 0)",
            name="ck_action_completion",
        ),
        sa.CheckConstraint("created_at < due_at", name="ck_action_due"),
        sa.ForeignKeyConstraint(
            ["completed_by_id"],
            ["users.id"],
        ),
        sa.ForeignKeyConstraint(
            ["creator_id"],
            ["users.id"],
        ),
        sa.ForeignKeyConstraint(
            ["hazard_id"],
            ["hazards.id"],
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_permanent_actions_hazard_id"), "permanent_actions", ["hazard_id"], unique=False)


def downgrade() -> None:
    op.drop_table("permanent_actions")
    op.drop_table("control_decisions")
    op.drop_table("temporary_controls")
