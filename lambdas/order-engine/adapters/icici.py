"""
PAPER TRADING ONLY until LIVE is explicitly enabled.
Not financial advice. Trading involves risk of loss.
Kill switch and duplicate-order filter always enforced.

lambdas/order-engine/adapters/icici.py
------------------------------------------
Low-level wrapper around the official breeze-connect SDK
(layers/breeze-connect/, pinned version - see that layer's
requirements.txt). Uses the REAL, verified SDK interface
(BreezeConnect, generate_session, place_order, get_order_detail) -
NOT a hand-rolled urllib client against guessed REST endpoints, per
the user's explicit decision after verified Breeze API facts
contradicted the original header-based-auth spec.

VERIFIED FACTS (confirmed against breeze-connect's PyPI page content
and official ICICI docs during this session - see conversation for
sources):
  - Base SDK usage: BreezeConnect(api_key=...).generate_session(
    api_secret=..., session_token=...)
  - Equity (cash) order fields: stock_code, exchange_code, product
    ("cash"), action, order_type, stoploss, quantity, price, validity
  - ⚠️ MARKET ORDERS ARE NOT PERMITTED by Breeze/SEBI regulation -
    confirmed explicitly in the official PyPI page's "Regulatory
    Changes" section ("Market orders are not permitted."). This
    adapter REJECTS any MARKET order outright rather than silently
    converting it - see icici_adapter.py's execute_order.
  - Breeze has NO client_order_id concept. Reconciliation uses
    get_order_detail(exchange_code, order_id) with the BROKER's own
    order_id (returned by place_order), never a client-supplied id.

# VERIFY items (could not be confirmed with full certainty from the
docs fetched in this session - verify against current Breeze docs
before relying on them):
  - The EXACT shape of place_order's return value (this code reads
    response fields defensively via .get() and treats an unexpected
    shape as PENDING/UNKNOWN rather than crashing, but the precise
    key names for order status, average price, etc. are marked below).
  - Whether get_order_detail requires additional parameters beyond
    exchange_code/order_id (e.g. some Breeze methods need
    from_date/to_date - not required for a single order lookup per
    the method name, but double check against current docs).
  - Exact set of order status strings Breeze returns (mapped below
    defensively - any unrecognized string maps to UNKNOWN, never
    silently treated as FILLED).
"""

import os
import time

from breeze_connect import BreezeConnect

from adapters.icici_credentials import get_credentials, clear_cache

TIMEOUT_NOTE = (
    "breeze-connect's underlying HTTP timeout is NOT independently "
    "configurable the way urllib.request.urlopen(timeout=...) is - this "
    "adapter relies on the SDK's own internal timeout behavior. # VERIFY "
    "this against the current SDK source if a custom timeout matters."
)


class SessionExpiredError(Exception):
    """Raised when Breeze rejects the current session_token. Callers
    must NOT auto-retry - the session requires manual refresh (see
    README.md) before any further order attempts for this adapter."""


class BrokerUnavailableError(Exception):
    """Raised on a Breeze-side failure that is not a session expiry and
    not a clean reject - e.g. a 5xx-equivalent or malformed response.
    Callers must NOT auto-retry; see icici_adapter.py's
    UNKNOWN_PENDING_REVIEW handling."""


def _redact(message: str, creds: dict) -> str:
    """Scrub api_key/api_secret/session_token out of any string before
    it is logged or raised. Applied to every error path in this module."""
    if not message:
        return message
    for key in ("api_key", "api_secret", "session_token"):
        value = creds.get(key)
        if value and value in message:
            message = message.replace(value, f"***REDACTED_{key.upper()}***")
    return message


def _get_client(force_refresh: bool = False) -> BreezeConnect:
    creds = get_credentials(force_refresh=force_refresh)
    client = BreezeConnect(api_key=creds["api_key"])
    try:
        client.generate_session(api_secret=creds["api_secret"], session_token=creds["session_token"])
    except Exception as e:  # noqa: BLE001 - redact before re-raising
        raise SessionExpiredError(_redact(f"generate_session failed: {e}", creds)) from None
    return client


def _map_status(breeze_status: str) -> str:
    # VERIFY: confirm the full set of Breeze order status strings
    # against current docs - this mapping is defensive (unknown ->
    # UNKNOWN) rather than assuming any unrecognized string is safe to
    # treat as a terminal state.
    return {
        "ordered": "PENDING",  # VERIFY
        "pending": "PENDING",  # VERIFY
        "executed": "FILLED",  # VERIFY
        "partially executed": "PARTIAL",  # VERIFY
        "rejected": "REJECTED",  # VERIFY
        "cancelled": "CANCELLED",  # VERIFY
        "freezed": "PENDING",  # VERIFY - margin freeze state, treated as still pending
    }.get((breeze_status or "").strip().lower(), "UNKNOWN")


def submit_order(order: dict) -> dict:
    """Places a LIMIT order via Breeze (MARKET orders are rejected
    before this function is ever called - see icici_adapter.py).
    NEVER retries internally. Returns a mapped result dict, or raises
    SessionExpiredError / BrokerUnavailableError."""
    creds = get_credentials()
    client = _get_client()

    try:
        # VERIFY: place_order's exact parameter list/order for a cash
        # equity order - confirmed field NAMES against docs, but the
        # SDK method signature itself (positional vs. all-kwargs) should
        # be double-checked against the installed package version.
        response = client.place_order(
            stock_code=order["symbol"],  # VERIFY: no :NSE suffix expected, per docs' "ITC"/"WIPRO" examples
            exchange_code="NSE",  # VERIFY: hardcoded NSE - confirm this project only trades NSE-listed India symbols
            product="cash",
            action=order["side"].lower(),
            order_type="limit",  # MARKET is never passed here - enforced by the caller
            stoploss="",  # VERIFY: empty string vs "0" - docs example uses empty string
            quantity=str(order["quantity"]),
            price=str(order["limit_price"]),
            validity="day",
        )
    except Exception as e:  # noqa: BLE001
        msg = _redact(str(e), creds)
        if "session" in msg.lower() or "login" in msg.lower():
            # Heuristic - Breeze's error message format for an expired
            # session is not fully confirmed (# VERIFY), so this checks
            # for likely keywords rather than a specific exception type.
            raise SessionExpiredError(msg) from None
        raise BrokerUnavailableError(msg) from None

    # VERIFY: confirm place_order's response envelope shape. Treating
    # it defensively: a dict with "Success" key holding the order
    # details, OR an "Error" key indicating rejection.
    if not isinstance(response, dict):
        raise BrokerUnavailableError("Breeze returned an unexpected (non-dict) response shape - # VERIFY response format")

    if response.get("Error"):
        return {
            "brokerOrderId": None,
            "status": "REJECTED",
            "fillPrice": 0.0,
            "fillQty": 0.0,
            "mode": "LIVE" if order.get("mode") == "LIVE" else "PAPER",
            "rawError": _redact(str(response.get("Error")), creds),
        }

    success = response.get("Success", {})
    order_id = success.get("order_id")  # VERIFY field name
    if not order_id:
        # Ambiguous: no error, but also no order_id - this is exactly
        # the "submission outcome unknown" case the caller must treat
        # as UNKNOWN_PENDING_REVIEW, never assume failure or success.
        raise BrokerUnavailableError("Breeze response had no Error but also no order_id - outcome unknown (# VERIFY response schema)")

    return {
        "brokerOrderId": order_id,
        "status": _map_status(success.get("status", "")),  # VERIFY field name
        "fillPrice": float(success.get("average_price", 0) or 0),  # VERIFY field name
        "fillQty": float(success.get("quantity", 0) or 0),  # VERIFY field name - Breeze may not return filled qty separately from requested qty at submission time
        "mode": "LIVE" if order.get("mode") == "LIVE" else "PAPER",
    }


def get_order_detail(exchange_code: str, order_id: str) -> dict | None:
    """Reconcile by the BROKER's own order_id (never a client-supplied
    id - Breeze has no such concept). Returns the mapped order dict, or
    None if Breeze has no record of this order_id."""
    creds = get_credentials()
    client = _get_client()

    try:
        # VERIFY: confirm get_order_detail's exact parameter names/shape
        response = client.get_order_detail(exchange_code=exchange_code, order_id=order_id)
    except Exception as e:  # noqa: BLE001
        msg = _redact(str(e), creds)
        if "session" in msg.lower() or "login" in msg.lower():
            raise SessionExpiredError(msg) from None
        raise BrokerUnavailableError(msg) from None

    if not isinstance(response, dict):
        raise BrokerUnavailableError("Breeze returned an unexpected (non-dict) response shape for get_order_detail - # VERIFY")

    success = response.get("Success")
    if not success:
        return None

    # VERIFY: get_order_detail may return a list (order history) rather
    # than a single dict - defensively handle both shapes.
    record = success[0] if isinstance(success, list) and success else success
    if not isinstance(record, dict):
        return None

    return {
        "brokerOrderId": record.get("order_id", order_id),  # VERIFY field name
        "status": _map_status(record.get("status", "")),  # VERIFY field name
        "fillPrice": float(record.get("average_price", 0) or 0),  # VERIFY field name
        "fillQty": float(record.get("quantity", 0) or 0),  # VERIFY field name
        "mode": "PAPER",
    }
