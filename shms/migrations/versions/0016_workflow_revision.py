"""Start optimistic concurrency tracking without rewriting historical decisions."""

import sqlalchemy as sa
from alembic import op

revision = "0016_workflow_revision"
down_revision = "0015_photo_feedback"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("hazards", sa.Column("workflow_revision", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    with op.batch_alter_table("hazards") as batch:
        batch.drop_column("workflow_revision")
