"""Index the common history order for imported and SQLite-generated timestamps."""

import sqlalchemy as sa

from alembic import op

revision = "abf6391d4507"
down_revision = "c71a6be0aa56"
branch_labels = None
depends_on = None

_INDEX = "idx_history_instant_id"
_TABLE = "prediction_history"


def upgrade() -> None:
    """Keep the previous indexes for older application versions during rollout."""
    instant = sa.func.replace(sa.column("timestamp"), ".000000", "")
    op.create_index(_INDEX, _TABLE, [instant, "id"])


def downgrade() -> None:
    """Remove only the additional sort index."""
    op.drop_index(_INDEX, table_name=_TABLE)
