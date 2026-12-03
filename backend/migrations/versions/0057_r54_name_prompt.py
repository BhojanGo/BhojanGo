"""R54: the customer's first name, asked after the sign-in code. Adds one nullable column; changes no existing row.

* users.name_prompt_skipped_at: when the customer chose "Skip" on "What should we call you?" (asked once:
  after a skip it isn't asked again, on any device). NULL: not skipped (or not asked yet).

Accounts made before this round without a name keep their stored placeholder ("BhojanGo customer"); the API
reads it as no name (identity/service/names.py), so nothing on QA is rewritten.

Revision ID: 0057_r54_name_prompt
Revises: 0056_r49_live_since_pan
"""
import sqlalchemy as sa
from alembic import op

revision = "0057_r54_name_prompt"
down_revision = "0056_r49_live_since_pan"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("name_prompt_skipped_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "name_prompt_skipped_at")
