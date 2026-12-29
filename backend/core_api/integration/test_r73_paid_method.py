"""R73 (real-phone check of v4): an India order paid by card inside Razorpay Checkout, after the app's pay button said
UPI, had a receipt reading "UPI · paid" (and a refund would have said "refunded to your UPI"). The order's
payment_method now follows the method Razorpay reports with payment.captured: card (EMI and pay later are cards),
UPI and net banking. A Razorpay wallet (Paytm) never becomes the order's "wallet", which is the BhojanGo wallet
(refunds of it credit the BhojanGo wallet), so the order keeps what it had."""
import os

import pytest
from httpx import ASGITransport, AsyncClient

from core_api.integration.test_orders_flow import login, new_order
from core_api.integration.test_r54_payments import _sql, razorpay_mock, rzp  # noqa: F401 (a fixture)

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_MIGRATED_DB_TESTS") != "1",
    reason="needs a migrated + seeded Postgres and Redis (set RUN_MIGRATED_DB_TESTS=1)",
)


@pytest.fixture
async def client():
    from core_api.main import app
    from shared.db import engine
    from shared.redis import close_redis

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    await close_redis()
    await engine.dispose()


async def _paid(client: AsyncClient, reported: str) -> tuple[str, str]:
    """An order chosen as UPI, paid in Razorpay Checkout with ``reported``: (order's payment_method, receipt's)."""
    cust = await login(client, "customer5.hyd@example.com")
    order = await new_order(client, cust)
    await _sql("UPDATE orders SET payment_method = 'upi' WHERE id = CAST(:o AS uuid)", o=order["id"])
    r = await client.post("/api/v1/payments/initiate", headers=cust, json={"order_id": order["id"], "payment_method_type": "upi"})
    assert r.status_code in (200, 201), r.text
    await rzp(client, "payment.captured", r.json()["checkout"]["order_id"], f"pay_{reported}_{order['id'][:8]}", method=reported, fee=700)
    stored = (await _sql("SELECT payment_method FROM orders WHERE id = CAST(:o AS uuid)", o=order["id"]))[0][0]
    shown = (await client.get(f"/api/v1/orders/{order['id']}", headers=cust)).json()["payment_method"]
    # never left waiting for the kitchen: the timeout sweep of later tests (R72's refund counts) must not see it
    await _sql("UPDATE orders SET status = 'delivered' WHERE id = CAST(:o AS uuid)", o=order["id"])
    return stored, shown


@pytest.mark.parametrize(("reported", "expected"), [("card", "card"), ("emi", "card"), ("upi", "upi"),
                                                      ("netbanking", "net_banking")])
async def test_the_order_names_the_method_razorpay_reports(client: AsyncClient, razorpay_mock, reported, expected) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    assert await _paid(client, reported) == (expected, expected)


async def test_a_razorpay_wallet_never_becomes_the_bhojango_wallet(client: AsyncClient, razorpay_mock) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    assert await _paid(client, "wallet") == ("upi", "upi")
