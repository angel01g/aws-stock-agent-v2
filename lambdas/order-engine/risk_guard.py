"""
PAPER TRADING ONLY. Not financial advice.
Trading involves risk of loss.

lambdas/order-engine/risk_guard.py
---------------------------------------
Every check returns {passed: bool, reason: str, details: dict}.
run_all_checks() runs them in the specified sequence and stops at the
first failure. The kill switch and duplicate-order filter are the two
checks that NEVER skip regardless of config - every other check is
conditional on its corresponding config cap being non-None.

FAIL CLOSED: any check that depends on a DynamoDB read treats a read
failure as a BLOCK, never as a pass-through. This is deliberate - an
order risk check that fails open (defaults to "allow" when it can't
verify) is a bigger risk than one that is occasionally too conservative.
"""

import os
import time
from datetime import datetime, timezone

import boto3
from boto3.dynamodb.conditions import Key

import config

dynamodb = boto3.resource("dynamodb")

SETTINGS_TABLE = os.environ["SETTINGS_TABLE"]
ORDERS_TABLE = os.environ["ORDERS_TABLE"]
PNL_HISTORY_TABLE = os.environ["PNL_HISTORY_TABLE"]
AUDIT_LOG_TABLE = os.environ["AUDIT_LOG_TABLE"]
# NOTE: risk_guard.py previously had no AuditLogTable reference at all
# (handler.py owned all audit writes). Layer 7 adds ONE narrow write
# path here - _write_rejection_audit, used only by the new India-MARKET
# rejection rule in check_input_sanity - rather than having every check
# in this module write its own audit entries (handler.py still owns
# the RECEIVED/RISK_CHECKED/BLOCKED/broker-response audit trail; this
# is an additional, more specific entry for this one rejection reason).

settings_table = dynamodb.Table(SETTINGS_TABLE)
orders_table = dynamodb.Table(ORDERS_TABLE)
pnl_history_table = dynamodb.Table(PNL_HISTORY_TABLE)
audit_log_table = dynamodb.Table(AUDIT_LOG_TABLE)


def _result(passed: bool, reason: str = "", details: dict | None = None) -> dict:
    return {"passed": passed, "reason": reason, "details": details or {}}


def _write_rejection_audit(order: dict, reason: str):
    try:
        audit_log_table.put_item(
            Item={
                "orderId": order.get("client_order_id") or "UNKNOWN",
                "timestamp": int(time.time() * 1000),
                "status": "REJECTED",
                "userId": order.get("userId", "unknown"),
                "mode": "RISK_GUARD",
                "reason": reason,
            }
        )
    except Exception as e:  # noqa: BLE001 - never let an audit write failure block the rejection itself
        print(f"AuditLog write failed for input-sanity rejection: {e}")


# =============================================================================
# 1. check_input_sanity
# =============================================================================

def check_input_sanity(order: dict) -> dict:
    symbol = order.get("symbol")
    side = order.get("side")
    order_type = order.get("order_type")
    quantity = order.get("quantity")
    limit_price = order.get("limit_price")
    client_order_id = order.get("client_order_id")

    if symbol not in config.ALLOWED_SYMBOLS:
        return _result(False, f"symbol '{symbol}' is not allowed")
    if side not in ("BUY", "SELL"):
        return _result(False, f"side must be BUY or SELL, got '{side}'")
    if order_type not in ("MARKET", "LIMIT"):
        return _result(False, f"order_type must be MARKET or LIMIT, got '{order_type}'")
    if symbol in config.INDIA_SYMBOLS and order_type == "MARKET":
        _write_rejection_audit(order, "MARKET orders are not permitted for India symbols (Breeze/SEBI restriction)")
        return _result(False, "MARKET orders are not permitted for India symbols - a LIMIT order with limit_price is required")
    try:
        quantity = float(quantity)
    except (TypeError, ValueError):
        return _result(False, "quantity must be numeric")
    if quantity <= 0 or quantity >= config.MAX_QUANTITY_SANITY:
        return _result(False, f"quantity must be > 0 and < {config.MAX_QUANTITY_SANITY}")
    if order_type == "LIMIT":
        try:
            limit_price = float(limit_price)
        except (TypeError, ValueError):
            return _result(False, "limit_price is required and must be numeric for LIMIT orders")
        if limit_price <= 0:
            return _result(False, "limit_price must be > 0 for LIMIT orders")
    if not client_order_id or not isinstance(client_order_id, str) or not client_order_id.strip():
        return _result(False, "client_order_id is required and must be non-empty")

    return _result(True)


# =============================================================================
# 2. check_kill_switch
# =============================================================================

def check_kill_switch(symbol: str) -> dict:
    try:
        resp = settings_table.get_item(Key={"settingKey": "KillSwitch"})
    except Exception as e:  # noqa: BLE001 - fail closed
        return _result(False, "kill switch check failed (read error) - blocking as a precaution", {"error": str(e)})

    item = resp.get("Item")
    kill_switch_active = bool(item and item.get("value") is True)
    if kill_switch_active:
        return _result(False, "kill switch is ON - all orders are halted")
    return _result(True)


# =============================================================================
# 3. check_market_hours
# =============================================================================

def check_market_hours(symbol: str) -> dict:
    hours = config.MARKET_HOURS.get(symbol)
    if hours is None:
        return _result(False, f"no market hours configured for '{symbol}' - blocking as a precaution")

    now_utc = datetime.now(timezone.utc).time()
    try:
        open_t = datetime.strptime(hours["open"], "%H:%M").time()
        close_t = datetime.strptime(hours["close"], "%H:%M").time()
    except (KeyError, ValueError) as e:
        return _result(False, f"invalid market hours config for '{symbol}' - blocking as a precaution", {"error": str(e)})

    if open_t <= close_t:
        is_open = open_t <= now_utc <= close_t
    else:
        # Overnight window (open > close, e.g. wraps past midnight UTC)
        is_open = now_utc >= open_t or now_utc <= close_t

    if not is_open:
        return _result(
            False,
            f"{hours['exchange']} is closed (market hours {hours['open']}-{hours['close']} UTC)",
            {"exchange": hours["exchange"]},
        )
    return _result(True)


# =============================================================================
# 4. check_max_order_value
# =============================================================================

def check_max_order_value(symbol: str, qty: float, price: float) -> dict:
    currency = config.SYMBOL_CURRENCY.get(symbol)
    cap = None
    if currency == "USD":
        cap = config.MAX_ORDER_VALUE_USD
    elif currency == "INR":
        cap = config.MAX_ORDER_VALUE_INR
    # Other currencies (GBP/JPY/AUD/EUR) have no configured cap in this
    # layer's spec - only USD/INR caps exist, so those symbols always
    # skip this check until a cap is added for their currency.

    if cap is None:
        return _result(True, "no cap configured for this symbol's currency")

    order_value = qty * price
    if order_value > cap:
        return _result(False, f"order value {order_value} exceeds cap {cap} {currency}")
    return _result(True)


# =============================================================================
# 5. check_daily_loss_limit
# =============================================================================

def check_daily_loss_limit(userId: str) -> dict:
    currency_caps = [c for c in (config.DAILY_LOSS_LIMIT_USD, config.DAILY_LOSS_LIMIT_INR) if c is not None]
    if not currency_caps:
        return _result(True, "no daily loss limit configured")

    # ⚠️ SCHEMA MISMATCH FLAG: PnLHistoryTable (01-storage.yaml) is keyed
    # PK=symbol, SK=timestamp - it tracks P&L PER SYMBOL, not per user.
    # There is no userId attribute path into this table as currently
    # designed, so a per-user daily realized-loss aggregate cannot
    # actually be computed from this table without either (a) adding a
    # userId attribute + GSI to PnLHistoryTable, or (b) deriving
    # per-user loss from OrdersTable's fill prices instead. Rather than
    # silently querying a key that will never match and returning a
    # false "no loss" pass, this fails closed (blocks) whenever a cap IS
    # configured, until the underlying table/GSI question is resolved -
    # flag this to the user explicitly before relying on it.
    if currency_caps:
        return _result(
            False,
            "daily loss limit is configured but cannot be verified - PnLHistoryTable has no per-user "
            "index yet (see code comment); blocking as a precaution rather than silently passing",
        )

    return _result(True)


# =============================================================================
# 6. check_duplicate_order (ALWAYS runs, never skipped)
# =============================================================================

def check_duplicate_order(userId: str, symbol: str, side: str) -> dict:
    cutoff_ms = int(
        (datetime.now(timezone.utc).timestamp() - config.DUPLICATE_FILTER_MINS * 60) * 1000
    )
    try:
        resp = orders_table.query(
            KeyConditionExpression=Key("userId").eq(userId),
            ScanIndexForward=False,
            Limit=20,  # recent orders only - duplicate window is short (minutes)
        )
    except Exception as e:  # noqa: BLE001 - fail closed
        return _result(False, "duplicate order check failed (read error) - blocking as a precaution", {"error": str(e)})

    for item in resp.get("Items", []):
        if item.get("symbol") == symbol and item.get("side") == side and int(item.get("timestamp", 0)) >= cutoff_ms:
            return _result(
                False,
                f"duplicate order: same symbol+side within the last {config.DUPLICATE_FILTER_MINS} minute(s)",
            )
    return _result(True)


# =============================================================================
# 7. check_max_daily_orders
# =============================================================================

def check_max_daily_orders(userId: str) -> dict:
    if config.MAX_DAILY_ORDERS is None:
        return _result(True, "no daily order cap configured")

    today_start_ms = int(
        datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0).timestamp() * 1000
    )
    try:
        resp = orders_table.query(
            KeyConditionExpression=Key("userId").eq(userId),
            ScanIndexForward=False,
        )
    except Exception as e:  # noqa: BLE001 - fail closed
        return _result(False, "daily order count check failed (read error) - blocking as a precaution", {"error": str(e)})

    count_today = sum(1 for item in resp.get("Items", []) if int(item.get("timestamp", 0)) >= today_start_ms)
    if count_today >= config.MAX_DAILY_ORDERS:
        return _result(False, f"daily order cap reached ({count_today}/{config.MAX_DAILY_ORDERS})")
    return _result(True)


# =============================================================================
# Orchestration
# =============================================================================

def run_all_checks(order: dict, userId: str, last_price: float | None) -> dict:
    results = []

    checks = [
        ("check_input_sanity", lambda: check_input_sanity(order)),
        ("check_kill_switch", lambda: check_kill_switch(order.get("symbol"))),
        ("check_market_hours", lambda: check_market_hours(order.get("symbol"))),
        (
            "check_max_order_value",
            lambda: check_max_order_value(order.get("symbol"), float(order.get("quantity", 0)), last_price or float(order.get("limit_price", 0) or 0)),
        ),
        ("check_daily_loss_limit", lambda: check_daily_loss_limit(userId)),
        ("check_duplicate_order", lambda: check_duplicate_order(userId, order.get("symbol"), order.get("side"))),
        ("check_max_daily_orders", lambda: check_max_daily_orders(userId)),
    ]

    for check_name, check_fn in checks:
        result = check_fn()
        results.append({"check": check_name, "passed": result["passed"], "reason": result["reason"]})
        if not result["passed"]:
            return {
                "passed": False,
                "failed_check": check_name,
                "reason": result["reason"],
                "results": results,
            }

    return {"passed": True, "failed_check": None, "reason": None, "results": results}
