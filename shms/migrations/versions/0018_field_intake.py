"""Keep original observation context and share a photo across separate hazard cases."""

import sqlalchemy as sa
from alembic import op

revision = "0018_field_intake"
down_revision = "0017_intake_evidence"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("hazard_events", sa.Column("evidence_photo_path", sa.String(300), nullable=True))
    op.create_index("ix_hazard_events_evidence_photo_path", "hazard_events", ["evidence_photo_path"])
    # Legacy evidence is unknown. Never infer an exception, connection or rationale from old rows.
    with op.batch_alter_table("hazards") as batch:
        batch.add_column(sa.Column("intake_context", sa.JSON(none_as_null=True), nullable=True))
        for name in ("photo_exception_reason", "photo_follow_up", "no_safe_action_reason", "residual_assessment_note"):
            batch.add_column(sa.Column(name, sa.Text(), nullable=True))
        batch.add_column(sa.Column("source_case_id", sa.Integer(), nullable=True))
        batch.create_foreign_key("fk_hazard_source_case", "hazards", ["source_case_id"], ["id"])
        batch.create_index("ix_hazards_source_case_id", ["source_case_id"])


def downgrade() -> None:
    op.drop_index("ix_hazard_events_evidence_photo_path", table_name="hazard_events")
    with op.batch_alter_table("hazard_events") as batch:
        batch.drop_column("evidence_photo_path")
    with op.batch_alter_table("hazards") as batch:
        batch.drop_constraint("fk_hazard_source_case", type_="foreignkey")
        batch.drop_index("ix_hazards_source_case_id")
        for name in (
            "source_case_id",
            "residual_assessment_note",
            "no_safe_action_reason",
            "photo_follow_up",
            "photo_exception_reason",
            "intake_context",
        ):
            batch.drop_column(name)
