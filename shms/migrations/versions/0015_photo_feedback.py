"""Add operational photo label proposals and decision history without backfilling historical outputs."""

import sqlalchemy as sa
from alembic import op

revision = "0015_photo_feedback"
down_revision = "0014_illustrated_asset_pins"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("hazards", sa.Column("feedback_execution", sa.Text(), nullable=True))
    op.create_table(
        "photo_feedback",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("hazard_id", sa.Integer(), sa.ForeignKey("hazards.id"), nullable=False),
        sa.Column("category", sa.String(40), nullable=False),
        sa.Column("proposed_label", sa.String(20), nullable=False),
        sa.Column("proposal_source", sa.String(20), nullable=False),
        sa.Column("proposer_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("proposed_at", sa.DateTime(), nullable=False),
        sa.Column("photo_path", sa.String(300), nullable=False),
        sa.Column("image_sha256", sa.String(64), nullable=False),
        sa.Column("provenance", sa.String(16), nullable=False),
        sa.Column("source_context", sa.String(20), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.UniqueConstraint("hazard_id", "category", name="uq_feedback_report_category"),
        sa.CheckConstraint(
            "category IN ('no_hard_hat','no_eye_protection','no_gloves','floor_liquid','walkway_obstruction')",
            name="ck_feedback_category",
        ),
        sa.CheckConstraint("proposed_label IN ('yes','no','uncertain','not_assessable')", name="ck_feedback_proposal"),
        sa.CheckConstraint("provenance IN ('real','synthetic','unknown')", name="ck_feedback_provenance"),
        sa.CheckConstraint(
            "(status = 'pending' AND revision = 0) OR (status IN ('approved','rejected') AND revision > 0)",
            name="ck_feedback_status_revision",
        ),
    )
    op.create_index("ix_feedback_status", "photo_feedback", ["status"])
    op.create_table(
        "photo_feedback_decisions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("feedback_id", sa.Integer(), sa.ForeignKey("photo_feedback.id"), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("label", sa.String(20), nullable=True),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("auditor_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(), nullable=False),
        sa.Column("provenance", sa.String(16), nullable=False),
        sa.UniqueConstraint("feedback_id", "revision", name="uq_feedback_decision_revision"),
        sa.CheckConstraint("revision > 0", name="ck_feedback_decision_revision"),
        sa.CheckConstraint(
            "(status = 'rejected' AND label IS NULL) OR "
            "(status = 'approved' AND label IS NOT NULL AND label IN ('yes','no','uncertain','not_assessable'))",
            name="ck_feedback_decision_label",
        ),
        sa.CheckConstraint("provenance IN ('real','synthetic','unknown')", name="ck_feedback_decision_provenance"),
    )


def downgrade() -> None:
    op.drop_table("photo_feedback_decisions")
    op.drop_table("photo_feedback")
    with op.batch_alter_table("hazards") as batch:
        batch.drop_column("feedback_execution")
