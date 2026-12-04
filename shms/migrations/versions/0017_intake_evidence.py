"""Keep the original submission identity and the suggestion offered at intake."""

import sqlalchemy as sa
from alembic import op

revision = "0017_intake_evidence"
down_revision = "0016_workflow_revision"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Later corrections and JPEG conversion make reconstruction from historical rows unreliable.
    op.add_column("hazards", sa.Column("intake_fingerprint", sa.String(64), nullable=True))
    op.add_column("hazards", sa.Column("initial_suggestion", sa.JSON(none_as_null=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("hazards") as batch:
        batch.drop_column("initial_suggestion")
        batch.drop_column("intake_fingerprint")
