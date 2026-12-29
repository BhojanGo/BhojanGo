"""R75: QA logins without the admin second step. Adds one column with a default; changes no existing row's meaning.

* users.mfa_exempt: true only for the QA accounts the QA-only qa-logins task sets up (infra/scripts/qa-logins.sh).
  identity/service/sessions.mfa_waived ignores it in production (and any environment named like production).

Revision ID: 0058_r75_mfa_exempt
Revises: 0057_r54_name_prompt
"""
import sqlalchemy as sa
from alembic import op

revision = "0058_r75_mfa_exempt"
down_revision = "0057_r54_name_prompt"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("mfa_exempt", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("users", "mfa_exempt")
