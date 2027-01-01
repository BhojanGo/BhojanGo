"""R86: "ask for a fix" on a restaurant's application: the admin's note, when it was reviewed and the history.

Additive only (three nullable / defaulted columns), so it is safe to run while the old code is live.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0059_r86_application_review"
down_revision = "0058_r75_mfa_exempt"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("restaurants", sa.Column("review_note", sa.String(500), nullable=True))
    op.add_column("restaurants", sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("restaurants", sa.Column("review_history", postgresql.JSONB(), server_default="[]", nullable=False))


def downgrade() -> None:
    op.drop_column("restaurants", "review_history")
    op.drop_column("restaurants", "reviewed_at")
    op.drop_column("restaurants", "review_note")
