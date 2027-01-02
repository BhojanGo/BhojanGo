"""R87: ends "no delivery partner" alerts whose order is already over. Changes only those alert rows' status.

Before R87 such an alert ended only when realtime saw the order end; an order cancelled or closed elsewhere (by city
ops, the QA tidy-up or the timeout sweeper) left its alert firing in admin Operations for good. Orders now end their
alert themselves (orders/service/order.py); this ends the ones left over.

Revision ID: 0061_r87_end_stale_alerts
Revises: 0060_r87_test_kitchens
"""
from alembic import op

revision = "0061_r87_end_stale_alerts"
down_revision = "0060_r87_test_kitchens"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        UPDATE ops_alerts a SET status = 'resolved', ends_at = now(), updated_at = now()
        FROM orders o
        WHERE a.status = 'firing' AND a.fingerprint = 'no-partner-' || o.id::text
          AND o.status IN ('picked_up', 'delivered', 'cancelled')
    """)


def downgrade() -> None:
    pass  # the alerts were stale: nothing to bring back
