"""initial empty schema

Created: 2026-11-17 17:44:36.011171
"""

from collections.abc import Sequence

revision: str = "e75f2e9ca6bb"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Apply this migration."""
    pass


def downgrade() -> None:
    """Undo this migration."""
    pass
