"""Equipment-linked reporting, editable observation context and assessed residual likelihood.

Historical scores are retained with their original basis. No asset, human
assessment or observation timestamp is invented for an existing record.
"""

import sqlalchemy as sa
from alembic import op

revision = "0013_equipment_assessment"
down_revision = "0012_remove_vest"
branch_labels = None
depends_on = None

COLUMNS = (
    ("equipment_id", sa.String(40)),
    ("observed_at", sa.String(40)),
    ("observation_source", sa.String(20)),
    ("assessment_note", sa.Text()),
    ("residual_likelihood", sa.Integer()),
    ("immediate_action", sa.Text()),
    ("cause_note", sa.Text()),
    ("source_action", sa.Text()),
    ("closure_evidence_note", sa.Text()),
)


def upgrade() -> None:
    for name, kind in COLUMNS:
        op.add_column("hazards", sa.Column(name, kind, nullable=True))
    op.add_column("hazards", sa.Column("risk_basis", sa.String(24), nullable=False, server_default="legacy_history"))
    op.create_index("ix_hazard_equipment", "hazards", ["equipment_id", "created_at"])
    with op.batch_alter_table("hazards") as batch:
        batch.create_check_constraint(
            "ck_residual_likelihood_1_5", "residual_likelihood IS NULL OR residual_likelihood BETWEEN 1 AND 5"
        )


def downgrade() -> None:
    with op.batch_alter_table("hazards") as batch:
        batch.drop_constraint("ck_residual_likelihood_1_5", type_="check")
        batch.drop_index("ix_hazard_equipment")
        batch.drop_column("risk_basis")
        for name, _ in reversed(COLUMNS):
            batch.drop_column(name)
