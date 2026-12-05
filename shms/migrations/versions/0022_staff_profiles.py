"""Add optional employee identifiers and principal plant assignments."""

import sqlalchemy as sa
from alembic import op

revision = "0022_staff_profiles"
down_revision = "0021_observations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("employee_id", sa.String(32), nullable=True))
    op.add_column("users", sa.Column("principal_plant", sa.String(100), nullable=True))
    op.create_index("ix_users_employee_id", "users", ["employee_id"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_users_employee_id", table_name="users")
    with op.batch_alter_table("users") as batch:
        batch.drop_column("principal_plant")
        batch.drop_column("employee_id")
