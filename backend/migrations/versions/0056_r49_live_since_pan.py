"""R49: when a restaurant went live, and India's PAN. Adds two nullable columns; changes no existing row.

* restaurants.live_since: set when an admin approves the restaurant (the tablet's "customers couldn't order"
  note counts only time after it: the R48 rehearsal showed one from before the restaurant was live). NULL for
  restaurants approved before this round: they count as live all along.
* restaurants.pan: India's Permanent Account Number (10 characters, AAAAA9999A), asked in the application's GST
  and bank step. Only used for TDS under section 194-O, which stays off (0%) until the accountant confirms.

Revision ID: 0056_r49_live_since_pan
Revises: 0055_menu_editing
"""
import sqlalchemy as sa
from alembic import op

revision = "0056_r49_live_since_pan"
down_revision = "0055_menu_editing"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("restaurants", sa.Column("live_since", sa.DateTime(timezone=True), nullable=True))
    op.add_column("restaurants", sa.Column("pan", sa.String(10), nullable=True))


def downgrade() -> None:
    op.drop_column("restaurants", "pan")
    op.drop_column("restaurants", "live_since")
