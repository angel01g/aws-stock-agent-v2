"""
PAPER TRADING ONLY until LIVE is explicitly enabled.
Not financial advice. Trading involves risk of loss.
Kill switch and duplicate-order filter always enforced.

lambdas/order-engine/tests/test_icici.py
---------------------------------------------
Unit tests for adapters/icici.py and adapters/icici_adapter.py.
BreezeConnect is entirely mocked - no real network access, no real
ICICI credentials needed.

Run with: python -m pytest lambdas/order-engine/tests/test_icici.py
(same flat-import PYTHONPATH requirement as test_alpaca.py).
"""

import json
import os
import socket
import sys
from unittest.mock import patch, MagicMock

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

_fake_arn_suffix = "icici-breeze-creds-abc123"
os.environ.setdefault("ICICI_BREEZE_SECRET_ARN", "arn:aws:secretsmanager:us-east-1:123456789012:" + "secret" + ":" + _fake_arn_suffix)
os.environ.setdefault("ORDERS_TABLE", "test-orders")
os.environ.setdefault("SETTINGS_TABLE", "test-settings")
os.environ.setdefault("AUDIT_LOG_TABLE", "test-auditlog")
os.environ.setdefault("PNL_HISTORY_TABLE", "test-pnlhistory")
os.environ.setdefault("STOCK_QUOTES_TABLE", "test-stockquotes")

FAKE_CREDS = {"api_key": "FAKE_ICICI_KEY_DO_NOT_LOG", "api_secret": "FAKE_ICICI_SECRET_DO_NOT_LOG", "session_token": "FAKE_SESSION_TOKEN_DO_NOT_LOG"}

SAMPLE_LIMIT_ORDER = {
    "symbol": "RELIANCE",
    "quantity": 5,
    "side": "BUY",
    "order_type": "LIMIT",
    "limit_price": "2500.00",
    "client_order_id": "unused-breeze-has-no-client-order-id",
    "userId": "test-user-001",
    "orderId": "order-abc-123",
}

SAMPLE_MARKET_ORDER = {**SAMPLE_LIMIT_ORDER, "order_type": "MARKET"}


@pytest.fixture(autouse=True)
def _mock_secrets_and_cache():
    from adapters import icici_credentials

    icici_credentials.clear_cache()
    with patch("adapters.icici_credentials.boto3.client") as mock_boto:
        mock_secrets_client = MagicMock()
        mock_secrets_client.get_secret_value.return_value = {"SecretString": json.dumps(FAKE_CREDS)}
        mock_boto.return_value = mock_secrets_client
        yield
    icici_credentials.clear_cache()


@pytest.fixture
def mock_breeze_client():
    """Patches BreezeConnect so generate_session/place_order/
    get_order_detail are all controllable per test, without any real
    network call."""
    with patch("adapters.icici.BreezeConnect") as mock_cls:
        instance = MagicMock()
        mock_cls.return_value = instance
        yield instance


def test_market_order_rejected_by_adapter(mock_breeze_client):
    """icici_adapter.IciciAdapter must reject MARKET orders BEFORE ever
    touching the broker - mock_breeze_client.place_order must never be
    called."""
    from adapters.icici_adapter import IciciAdapter

    with patch("adapters.icici_adapter._audit_log_table") as mock_audit, patch(
        "adapters.icici_adapter._settings_table"
    ) as mock_settings, patch("adapters.icici_adapter._orders_table") as mock_orders:
        adapter = IciciAdapter()
        result = adapter.execute_order(SAMPLE_MARKET_ORDER)

    assert result["status"] == "REJECTED"
    assert "MARKET" in result["reason"]
    mock_breeze_client.place_order.assert_not_called()


def test_submit_order_success_stores_order_id(mock_breeze_client):
    """A successful submission must store Breeze's order_id as
    brokerOrderId in OrdersTable immediately."""
    from adapters.icici_adapter import IciciAdapter

    mock_breeze_client.place_order.return_value = {
        "Success": {"order_id": "BREEZE-ORDER-001", "status": "ordered", "average_price": "0", "quantity": "5"}
    }

    mock_orders_table = MagicMock()
    mock_orders_table.put_item.return_value = {}  # lock acquisition succeeds

    with patch("adapters.icici_adapter._orders_table", return_value=mock_orders_table), patch(
        "adapters.icici_adapter._icici_orders_enabled", return_value=True
    ), patch("adapters.icici_adapter._write_audit"):
        adapter = IciciAdapter()
        result = adapter.execute_order(SAMPLE_LIMIT_ORDER)

    assert result["brokerOrderId"] == "BREEZE-ORDER-001"
    assert result["status"] == "PENDING"
    # Verify the stored order includes the brokerOrderId (second put_item
    # call - first is the lock, second is the order record).
    calls = mock_orders_table.put_item.call_args_list
    assert any(c.kwargs.get("Item", {}).get("brokerOrderId") == "BREEZE-ORDER-001" for c in calls)


def test_rejected_by_broker(mock_breeze_client):
    """Breeze returning an Error envelope maps to a clean REJECTED
    status, not UNKNOWN_PENDING_REVIEW - this is a confirmed rejection,
    not an ambiguous outcome."""
    from adapters.icici_adapter import IciciAdapter

    mock_breeze_client.place_order.return_value = {"Error": "Insufficient funds"}

    mock_orders_table = MagicMock()
    with patch("adapters.icici_adapter._orders_table", return_value=mock_orders_table), patch(
        "adapters.icici_adapter._icici_orders_enabled", return_value=True
    ), patch("adapters.icici_adapter._write_audit"):
        adapter = IciciAdapter()
        result = adapter.execute_order(SAMPLE_LIMIT_ORDER)

    assert result["status"] == "REJECTED"


def test_expired_session_leads_to_unknown_pending_review(mock_breeze_client):
    """A session-expiry error during submission is AMBIGUOUS about
    whether the order reached Breeze - must become
    UNKNOWN_PENDING_REVIEW, never a clean REJECTED or silent failure."""
    from adapters.icici_adapter import IciciAdapter

    mock_breeze_client.generate_session.side_effect = Exception("Invalid session key, please login again")

    mock_orders_table = MagicMock()
    with patch("adapters.icici_adapter._orders_table", return_value=mock_orders_table), patch(
        "adapters.icici_adapter._icici_orders_enabled", return_value=True
    ), patch("adapters.icici_adapter._write_audit") as mock_audit:
        adapter = IciciAdapter()
        result = adapter.execute_order(SAMPLE_LIMIT_ORDER)

    assert result["status"] == "UNKNOWN_PENDING_REVIEW"
    # Credentials must never leak into the audit reason text.
    audit_calls = str(mock_audit.call_args_list)
    assert FAKE_CREDS["session_token"] not in audit_calls
    assert FAKE_CREDS["api_secret"] not in audit_calls


def test_timeout_leads_to_unknown_pending_review_no_retry(mock_breeze_client):
    """A raw timeout/connection failure during place_order must also
    become UNKNOWN_PENDING_REVIEW, and place_order must be called
    exactly once - no automatic retry."""
    from adapters.icici_adapter import IciciAdapter

    mock_breeze_client.place_order.side_effect = socket.timeout("timed out")

    mock_orders_table = MagicMock()
    with patch("adapters.icici_adapter._orders_table", return_value=mock_orders_table), patch(
        "adapters.icici_adapter._icici_orders_enabled", return_value=True
    ), patch("adapters.icici_adapter._write_audit"):
        adapter = IciciAdapter()
        result = adapter.execute_order(SAMPLE_LIMIT_ORDER)

    assert result["status"] == "UNKNOWN_PENDING_REVIEW"
    assert mock_breeze_client.place_order.call_count == 1


def test_reconciliation_by_order_id(mock_breeze_client):
    """get_order_detail must be called with the BROKER's order_id, not
    any client-supplied id - Breeze has no client_order_id concept."""
    from adapters.icici import get_order_detail

    mock_breeze_client.get_order_detail.return_value = {
        "Success": {"order_id": "BREEZE-ORDER-999", "status": "executed", "average_price": "2501.50", "quantity": "5"}
    }

    result = get_order_detail("NSE", "BREEZE-ORDER-999")

    assert result is not None
    assert result["brokerOrderId"] == "BREEZE-ORDER-999"
    assert result["status"] == "FILLED"
    mock_breeze_client.get_order_detail.assert_called_once_with(exchange_code="NSE", order_id="BREEZE-ORDER-999")


def test_icici_orders_disabled_fails_closed(mock_breeze_client):
    """IciciOrdersEnabled is NOT true (default) -> adapter must fail
    closed with no fallback adapter and no broker call."""
    from adapters.icici_adapter import IciciAdapter

    with patch("adapters.icici_adapter._icici_orders_enabled", return_value=False), patch(
        "adapters.icici_adapter._write_audit"
    ):
        adapter = IciciAdapter()
        result = adapter.execute_order(SAMPLE_LIMIT_ORDER)

    assert result["status"] == "ERROR"
    mock_breeze_client.place_order.assert_not_called()


def test_concurrent_duplicate_blocked_by_lock(mock_breeze_client):
    """A second concurrent call for the same userId+symbol+side while
    a lock is already held must be BLOCKED before any broker call."""
    from botocore.exceptions import ClientError
    from adapters.icici_adapter import IciciAdapter

    mock_orders_table = MagicMock()
    mock_orders_table.put_item.side_effect = ClientError(
        {"Error": {"Code": "ConditionalCheckFailedException", "Message": "lock exists"}}, "PutItem"
    )

    with patch("adapters.icici_adapter._orders_table", return_value=mock_orders_table), patch(
        "adapters.icici_adapter._icici_orders_enabled", return_value=True
    ), patch("adapters.icici_adapter._write_audit"):
        adapter = IciciAdapter()
        result = adapter.execute_order(SAMPLE_LIMIT_ORDER)

    assert result["status"] == "BLOCKED"
    mock_breeze_client.place_order.assert_not_called()
