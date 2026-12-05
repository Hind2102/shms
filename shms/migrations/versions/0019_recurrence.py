"""Record human occurrence decisions and investigation history without inferring legacy links."""

import sqlalchemy as sa
from alembic import op

revision = "0019_recurrence"
down_revision = "0018_field_intake"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "occurrence_links",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("left_id", sa.Integer(), sa.ForeignKey("hazards.id"), nullable=False),
        sa.Column("right_id", sa.Integer(), sa.ForeignKey("hazards.id"), nullable=False),
        sa.Column("decision", sa.String(12), nullable=False),
        sa.Column("match_basis", sa.String(24), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("actor_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("decided_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("left_id", "right_id", name="uq_occurrence_pair"),
        sa.CheckConstraint("left_id < right_id", name="ck_occurrence_order"),
        sa.CheckConstraint("decision IN ('same','repeat','rejected')", name="ck_occurrence_decision"),
    )
    op.create_index("ix_occurrence_right", "occurrence_links", ["right_id"])
    op.create_table(
        "investigations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("hazard_id", sa.Integer(), sa.ForeignKey("hazards.id"), nullable=False),
        sa.Column("created_by_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("trigger_snapshot", sa.JSON(), nullable=False),
        sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("due_at", sa.DateTime(), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("closed_at", sa.DateTime()),
        sa.Column("merged_into_id", sa.Integer(), sa.ForeignKey("investigations.id")),
        sa.CheckConstraint("status IN ('open','monitoring','closed','merged')", name="ck_investigation_status"),
    )
    op.create_index("ix_investigation_anchor", "investigations", ["hazard_id"])
    op.create_table(
        "investigation_revisions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("investigation_id", sa.Integer(), sa.ForeignKey("investigations.id"), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("actor_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("at", sa.DateTime(), nullable=False),
        sa.Column("record", sa.JSON(), nullable=False),
        sa.UniqueConstraint("investigation_id", "revision", name="uq_investigation_revision"),
    )


def downgrade() -> None:
    op.drop_table("investigation_revisions")
    op.drop_table("investigations")
    op.drop_table("occurrence_links")
