"""R87: test restaurants. Adds one column with a default; changes no existing row's meaning.

* restaurants.is_test: a restaurant made by a test run (the QA rehearsals mark theirs through the admin API). Customers
  never see one in a list, search, city page or the website's directory; an admin still does, and a direct link still
  opens it (the rehearsal's customers order from it that way).

Revision ID: 0060_r87_test_kitchens
Revises: 0059_r86_application_review
"""
import sqlalchemy as sa
from alembic import op

revision = "0060_r87_test_kitchens"
down_revision = "0059_r86_application_review"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("restaurants", sa.Column("is_test", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("restaurants", "is_test")
