"""
PAPER TRADING ONLY until LIVE is explicitly enabled.
Not financial advice. Trading involves risk of loss.

lambdas/order-engine/tests/test_alpaca.py
------------------------------------------------
Unit tests for adapters/alpaca.py. ALL HTTP calls are mocked via
unittest.mock - no real network access, no real Alpaca credentials
needed to run these.

Run with: python -m pytest lambdas/order-engine/tests/test_alpaca.py
(requires the lambdas/order-engine/ directory on PYTHONPATH, since this
Lambda's modules use flat imports - see adapters/alpaca_adapter.py's
import-path note for why).
"""

import io
import json
import os
import socket
import sys
import urllib.error
from unittest.mock import patch, MagicMock

import pytest

# Ensure flat imports resolve the same way they do inside the deployed
# Lambda (order-engine/ as the import root, not a package with dots).
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

os.environ.setdefault("ALPACA_PAPER_SECRET_ARN", "arn:aws:secretsmanager:us-east-1:123456789012:secret:test-paper")
os.environ.setdefault("ALPACA_LIVE_SECRET_ARN", "arn:aws:secretsmanager:us-east-1:123456789012:secret:test-live")

from adapters import alpaca  # noqa: E402


FAKE_CREDS = {"api_key": "FAKE_KEY_DO_NOT_LOG", "api_secret": "FAKE_SECRET_DO_NOT_LOG"}


def _make_http_response(status_dict: dict):
    """Builds a context-manager-compatible fake urlopen response."""
    body_bytes = json.dumps(status_dict).encode()
    mock_resp = MagicMock()
    mock_resp.read.return_value = body_bytes
    mock_resp.__enter__.return_value = mock_resp
    mock_resp.__exit__.return_value = False
    return mock_resp


def _make_http_error(code: int, body: dict | None = None):
    body_bytes = json.dumps(body or {"message": "error"}).encode()
    err = urllib.error.HTTPError(url="http://test", code=code, msg="error", hdrs=None, fp=io.BytesIO(body_bytes))
    return err


@pytest.fixture(autouse=True)
def _mock_credentials():
    """Every test gets fake credentials without hitting Secrets Manager,
    and the lru_cache is cleared between tests so one test's cached
    credentials don't leak into another's assertions."""
    alpaca._get_credentials.cache_clear()
    with patch("adapters.alpaca.boto3.client") as mock_boto:
        mock_secrets_client = MagicMock()
        mock_secrets_client.get_secret_value.return_value = {"SecretString": json.dumps(FAKE_CREDS)}
        mock_boto.return_value = mock_secrets_client
        yield
    alpaca._get_credentials.cache_clear()


SAMPLE_ORDER = {
    "symbol": "AAPL",
    "quantity": 10,
    "side": "BUY",
    "order_type": "MARKET",
    "client_order_id": "test-client-order-id-123",
}


def test_submit_order_filled():
    alpaca_response = {
        "id": "broker-order-abc",
        "status": "filled",
        "filled_avg_price": "150.25",
        "filled_qty": "10",
    }
    with patch("adapters.alpaca.urllib.request.urlopen", return_value=_make_http_response(alpaca_response)):
        result = alpaca.submit_order(SAMPLE_ORDER, "PAPER")

    assert result["status"] == "FILLED"
    assert result["fillPrice"] == 150.25
    assert result["fillQty"] == 10.0
    assert result["brokerOrderId"] == "broker-order-abc"
    assert result["mode"] == "PAPER"


def test_submit_order_rejected():
    alpaca_response = {"id": "broker-order-xyz", "status": "rejected", "filled_avg_price": None, "filled_qty": None}
    with patch("adapters.alpaca.urllib.request.urlopen", return_value=_make_http_response(alpaca_response)):
        result = alpaca.submit_order(SAMPLE_ORDER, "PAPER")

    assert result["status"] == "REJECTED"
    assert result["fillPrice"] == 0.0


def test_submit_order_http_error():
    with patch("adapters.alpaca.urllib.request.urlopen", side_effect=_make_http_error(422, {"message": "unprocessable"})):
        with pytest.raises(RuntimeError) as exc_info:
            alpaca.submit_order(SAMPLE_ORDER, "PAPER")

    assert "422" in str(exc_info.value)
    # Credentials must never appear in the raised exception message.
    assert FAKE_CREDS["api_key"] not in str(exc_info.value)
    assert FAKE_CREDS["api_secret"] not in str(exc_info.value)


def test_submit_order_timeout():
    with patch("adapters.alpaca.urllib.request.urlopen", side_effect=socket.timeout("timed out")):
        with pytest.raises(socket.timeout):
            alpaca.submit_order(SAMPLE_ORDER, "PAPER")


def test_get_order_by_client_id_found():
    alpaca_response = {"id": "broker-order-found", "status": "filled", "filled_avg_price": "151.0", "filled_qty": "5"}
    with patch("adapters.alpaca.urllib.request.urlopen", return_value=_make_http_response(alpaca_response)):
        result = alpaca.get_order_by_client_id("some-client-id", "PAPER")

    assert result is not None
    assert result["brokerOrderId"] == "broker-order-found"
    assert result["status"] == "FILLED"


def test_get_order_by_client_id_not_found():
    with patch("adapters.alpaca.urllib.request.urlopen", side_effect=_make_http_error(404)):
        result = alpaca.get_order_by_client_id("missing-client-id", "PAPER")

    assert result is None


def test_get_order_by_client_id_server_error():
    with patch("adapters.alpaca.urllib.request.urlopen", side_effect=_make_http_error(500)):
        with pytest.raises(urllib.error.HTTPError):
            alpaca.get_order_by_client_id("some-client-id", "PAPER")


def test_no_retry_on_submission_failure():
    mock_urlopen = MagicMock(side_effect=_make_http_error(500))
    with patch("adapters.alpaca.urllib.request.urlopen", mock_urlopen):
        with pytest.raises(RuntimeError):
            alpaca.submit_order(SAMPLE_ORDER, "PAPER")

    assert mock_urlopen.call_count == 1


def test_reconcile_before_submit():
    """Exercises AlpacaAdapter.execute_order (not just the low-level
    alpaca.py functions) to verify the reconcile-before-submit ordering
    actually happens at the adapter layer, which is where the no-op-
    on-duplicate-submission guarantee really matters."""
    from adapters.alpaca_adapter import AlpacaAdapter

    existing_result = {"brokerOrderId": "already-exists", "status": "FILLED", "fillPrice": 149.0, "fillQty": 10.0, "mode": "PAPER"}

    with patch("adapters.alpaca_adapter.get_order_by_client_id", return_value=existing_result) as mock_get, patch(
        "adapters.alpaca_adapter.submit_order"
    ) as mock_submit:
        adapter = AlpacaAdapter("PAPER")
        result = adapter.execute_order(SAMPLE_ORDER)

    mock_get.assert_called_once_with(SAMPLE_ORDER["client_order_id"], "PAPER")
    mock_submit.assert_not_called()
    assert result == existing_result
