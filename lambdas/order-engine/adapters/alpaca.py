"""
PAPER TRADING ONLY until LIVE is explicitly enabled.
Not financial advice. Trading involves risk of loss.

lambdas/order-engine/adapters/alpaca.py
-------------------------------------------
Low-level Alpaca HTTP client. stdlib urllib only - no requests library,
per project constraint (keeps the Lambda deployment package small and
avoids an extra third-party dependency for what is a handful of HTTP
calls).

CREDENTIALS: read from Secrets Manager once per Lambda execution
environment (cached via lru_cache keyed on secret ARN), never logged,
never included in any raised exception message.

NO AUTO-RETRY: submit_order() never retries on its own. The caller
(AlpacaAdapter.execute_order) is responsible for calling
get_order_by_client_id() FIRST to check whether an order with this
client_order_id was already accepted, before ever calling submit_order
again for the same logical order.
"""

import json
import os
import urllib.error
import urllib.request
from functools import lru_cache

import boto3

PAPER_BASE = "https://paper-api.alpaca.markets"
LIVE_BASE = "https://api.alpaca.markets"
ORDERS_PATH = "/v2/orders"
TIMEOUT_S = 10


@lru_cache(maxsize=2)
def _get_credentials(secret_arn: str) -> dict:
    """Cached per Lambda execution environment (not persisted beyond the
    container's lifetime). Never log the returned values."""
    client = boto3.client("secretsmanager")
    resp = client.get_secret_value(SecretId=secret_arn)
    return json.loads(resp["SecretString"])


def _base_url(mode: str) -> str:
    if mode == "LIVE":
        return LIVE_BASE
    return PAPER_BASE


def _secret_arn(mode: str) -> str:
    if mode == "LIVE":
        return os.environ["ALPACA_LIVE_SECRET_ARN"]
    return os.environ["ALPACA_PAPER_SECRET_ARN"]


def _headers(mode: str) -> dict:
    creds = _get_credentials(_secret_arn(mode))
    return {
        "APCA-API-KEY-ID": creds["api_key"],
        "APCA-API-SECRET-KEY": creds["api_secret"],
        "Content-Type": "application/json",
    }


def _map_status(alpaca_status: str) -> str:
    return {
        "accepted": "PENDING",
        "pending_new": "PENDING",
        "new": "PENDING",
        "partially_filled": "PARTIAL",
        "filled": "FILLED",
        "rejected": "REJECTED",
        "canceled": "CANCELLED",
        "expired": "CANCELLED",
    }.get(alpaca_status, "UNKNOWN")


def submit_order(order: dict, mode: str) -> dict:
    """Submit order to Alpaca. NEVER auto-retries. On any error, the
    caller must check get_order_by_client_id() first before attempting
    another submission for the same client_order_id."""
    payload = json.dumps(
        {
            "symbol": order["symbol"],
            "qty": str(order["quantity"]),
            "side": order["side"].lower(),
            "type": order["order_type"].lower(),
            "time_in_force": "day",
            "limit_price": str(order.get("limit_price", "")) if order["order_type"] == "LIMIT" else None,
            "client_order_id": order["client_order_id"],
        }
    ).encode()

    url = _base_url(mode) + ORDERS_PATH
    req = urllib.request.Request(url, data=payload, headers=_headers(mode), method="POST")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
            body = json.loads(resp.read())
            return {
                "brokerOrderId": body["id"],
                "status": _map_status(body["status"]),
                "fillPrice": float(body.get("filled_avg_price") or 0),
                "fillQty": float(body.get("filled_qty") or 0),
                "mode": mode,
            }
    except urllib.error.HTTPError as e:
        err_body = e.read().decode()
        # err_body is Alpaca's own error response text - it does not
        # contain our credentials (those are in headers, read-only on
        # the request object, never echoed by Alpaca's error responses).
        # Still constructed via `from None` to suppress chaining the
        # original exception object, which could otherwise carry the
        # request (and its headers) into a traceback/log downstream.
        raise RuntimeError(f"Alpaca HTTP {e.code}: {err_body}") from None


def get_order_by_client_id(client_order_id: str, mode: str) -> dict | None:
    """Reconcile: check if an order with this client_order_id already
    exists at Alpaca before any (re)submission attempt. Returns the
    mapped order dict, or None if Alpaca has no record of it (404)."""
    url = _base_url(mode) + ORDERS_PATH + ":by_client_order_id" + f"?client_order_id={client_order_id}"
    req = urllib.request.Request(url, headers=_headers(mode), method="GET")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
            body = json.loads(resp.read())
            return {
                "brokerOrderId": body["id"],
                "status": _map_status(body["status"]),
                "fillPrice": float(body.get("filled_avg_price") or 0),
                "fillQty": float(body.get("filled_qty") or 0),
                "mode": mode,
            }
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise
