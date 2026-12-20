"""
PAPER TRADING ONLY until LIVE is explicitly enabled.
Not financial advice. Trading involves risk of loss.
Kill switch and duplicate-order filter always enforced.

lambdas/order-engine/adapters/icici_adapter.py
--------------------------------------------------
High-level ICICI adapter implementing the full safety contract:

  1. MARKET orders for India symbols are REJECTED outright - never
     silently converted to LIMIT. Breeze/SEBI regulation does not
     permit market orders via this API (confirmed in icici.py's
     module docstring).
  2. Fails CLOSED when SettingsTable's "IciciOrdersEnabled" flag is not
     explicitly true (default false) - no fallback adapter, no silent
     PaperAdapter substitution. A disabled/misconfigured flag means
     "do not place this order", returned as an ERROR result.
  3. Before any broker call, writes a CONDITIONAL PutItem lock row to
     OrdersTable so a concurrent duplicate submission for the same
     symbol+side cannot reach Breeze twice. The lock uses
     ConditionExpression=attribute_not_exists(...) so only the first
     caller wins the race; a second concurrent caller gets a
     ConditionalCheckFailedException and must NOT proceed to submit.
  4. On place_order returning without a usable order_id (timeout,
     ambiguous response, or any BrokerUnavailableError), the order is
     marked status=UNKNOWN_PENDING_REVIEW, written to AuditLog, and
     resubmission for the same symbol+side is blocked until a human
     resolves it manually (the lock row stays in place - this module
     never auto-clears an UNKNOWN_PENDING_REVIEW lock).
  5. Reconciliation is by Breeze's own order_id (get_order_detail) -
     Breeze has no client_order_id concept.

INDIA_SYMBOLS extends as verified - only symbols actually tradable via
this account/API key should be added here.
"""

import os
import time
import uuid
from datetime import datetime, timezone

import boto3
from boto3.dynamodb.conditions import Key

from adapters.icici import submit_order, get_order_detail, SessionExpiredError, BrokerUnavailableError
from broker_adapter import BrokerAdapter

INDIA_SYMBOLS = ["RELIANCE"]  # extend as verified

dynamodb = boto3.resource("dynamodb")


def _orders_table():
    return dynamodb.Table(os.environ["ORDERS_TABLE"])


def _settings_table():
    return dynamodb.Table(os.environ["SETTINGS_TABLE"])


def _audit_log_table():
    return dynamodb.Table(os.environ["AUDIT_LOG_TABLE"])


def _icici_orders_enabled() -> bool:
    """Fail CLOSED: any read error, missing item, or non-true value
    means disabled. There is no code path where a read failure results
    in treating ICICI orders as enabled."""
    try:
        resp = _settings_table().get_item(Key={"settingKey": "IciciOrdersEnabled"})
    except Exception:  # noqa: BLE001 - fail closed
        return False
    item = resp.get("Item")
    return bool(item and item.get("value") is True)


def _write_audit(order_id: str, status: str, userId: str, extra: dict | None = None):
    now_ms = int(time.time() * 1000)
    item = {"orderId": order_id, "timestamp": now_ms, "status": status, "userId": userId, "mode": "ICICI"}
    if extra:
        item.update(extra)
    try:
        _audit_log_table().put_item(Item=item)
    except Exception as e:  # noqa: BLE001 - never block order processing on an audit write failure
        print(f"AuditLog write failed for order {order_id[:8]} status={status}: {e}")


def _lock_key(userId: str, symbol: str, side: str) -> str:
    return f"ICICI_LOCK#{userId}#{symbol}#{side}"


def _acquire_lock(userId: str, symbol: str, side: str, order_id: str) -> bool:
    """Conditional PutItem: only succeeds if no lock row already exists
    for this userId+symbol+side. Returns True if this call won the
    race, False if a concurrent submission already holds the lock."""
    lock_id = _lock_key(userId, symbol, side)
    try:
        _orders_table().put_item(
            Item={
                "userId": userId,
                "orderId": lock_id,
                "symbol": symbol,
                "side": side,
                "status": "LOCKED",
                "lockedForOrderId": order_id,
                "timestamp": int(time.time() * 1000),
            },
            ConditionExpression="attribute_not_exists(orderId)",
        )
        return True
    except Exception as e:  # noqa: BLE001
        # ConditionalCheckFailedException (lock already held) or any
        # other DynamoDB error - either way, do NOT proceed to submit.
        # Fail closed: an error acquiring the lock is treated the same
        # as "lock already held" (cannot confirm it's safe to proceed).
        print(f"ICICI lock acquisition failed for {userId[:8]}/{symbol}/{side}: {type(e).__name__}")
        return False


def _release_lock(userId: str, symbol: str, side: str):
    """Only called after a CLEAN terminal outcome (FILLED, REJECTED,
    CANCELLED) - never after UNKNOWN_PENDING_REVIEW, which must stay
    locked until a human resolves it."""
    lock_id = _lock_key(userId, symbol, side)
    try:
        _orders_table().delete_item(Key={"userId": userId, "orderId": lock_id})
    except Exception as e:  # noqa: BLE001
        print(f"ICICI lock release failed for {userId[:8]}/{symbol}/{side}: {e}")


class IciciAdapter(BrokerAdapter):
    def execute_order(self, order: dict) -> dict:
        symbol = order["symbol"]
        side = order["side"]
        userId = order.get("userId", "unknown")
        order_id = order.get("orderId") or str(uuid.uuid4())

        # --- 1. Reject MARKET orders outright (never silently convert) ---
        if order.get("order_type") == "MARKET":
            _write_audit(order_id, "REJECTED", userId, {"reason": "MARKET orders are not permitted for India symbols (Breeze/SEBI restriction)"})
            return {
                "orderId": order_id,
                "status": "REJECTED",
                "fillPrice": None,
                "fillQty": 0,
                "brokerOrderId": None,
                "mode": "ICICI",
                "timestamp": int(time.time() * 1000),
                "reason": "MARKET orders are not permitted for India symbols - a limit_price is required",
            }

        # --- 2. Fail closed if ICICI orders are not explicitly enabled ---
        if not _icici_orders_enabled():
            _write_audit(order_id, "ERROR", userId, {"reason": "IciciOrdersEnabled is not true - failing closed"})
            return {
                "orderId": order_id,
                "status": "ERROR",
                "fillPrice": None,
                "fillQty": 0,
                "brokerOrderId": None,
                "mode": "ICICI",
                "timestamp": int(time.time() * 1000),
                "reason": "ICICI order routing is disabled (IciciOrdersEnabled setting is not true)",
            }

        # --- 3. Acquire the concurrent-duplicate lock BEFORE any broker call ---
        if not _acquire_lock(userId, symbol, side, order_id):
            _write_audit(order_id, "BLOCKED", userId, {"reason": "concurrent duplicate submission lock already held for this symbol+side"})
            return {
                "orderId": order_id,
                "status": "BLOCKED",
                "fillPrice": None,
                "fillQty": 0,
                "brokerOrderId": None,
                "mode": "ICICI",
                "timestamp": int(time.time() * 1000),
                "reason": "Another order for this symbol+side is already in flight or pending manual review",
            }

        # --- 4. Submit (never retries internally) ---
        try:
            # Layer 8 UPDATE: "mode" now reflects the actual trading mode
            # passed down from get_adapter()/handler.py, not a hardcoded
            # "PAPER" - Breeze itself has no separate paper/live client
            # distinction (see broker_adapter.py's get_adapter() comment);
            # whatever account the Secrets Manager credentials point to
            # is where orders actually go, regardless of this "mode"
            # label. The label is informational only, for audit/display.
            order_with_mode = {**order, "mode": order.get("mode", "PAPER")}
            result = submit_order(order_with_mode)
        except SessionExpiredError as e:
            _write_audit(order_id, "ERROR", userId, {"reason": f"ICICI session expired: {e}"})
            # Session expiry is ambiguous about whether the order reached
            # Breeze - treat as UNKNOWN_PENDING_REVIEW, not a clean error,
            # and do NOT release the lock.
            self._write_unknown_pending(order_id, userId, symbol, side, f"session expired during submission: {e}")
            return self._unknown_pending_result(order_id)
        except BrokerUnavailableError as e:
            _write_audit(order_id, "UNKNOWN_PENDING_REVIEW", userId, {"reason": str(e)})
            self._write_unknown_pending(order_id, userId, symbol, side, str(e))
            return self._unknown_pending_result(order_id)

        # --- 5. Store brokerOrderId immediately, release lock on clean terminal outcome ---
        if result.get("brokerOrderId"):
            self._store_order(order_id, userId, symbol, side, result)
            if result["status"] in ("FILLED", "REJECTED", "CANCELLED"):
                _release_lock(userId, symbol, side)
            # PENDING/PARTIAL/UNKNOWN stay locked until reconciled.
            _write_audit(order_id, result["status"], userId, {"brokerOrderId": result["brokerOrderId"]})
            return {
                "orderId": order_id,
                "status": result["status"],
                "fillPrice": result.get("fillPrice"),
                "fillQty": result.get("fillQty"),
                "brokerOrderId": result["brokerOrderId"],
                "mode": "ICICI",
                "timestamp": int(time.time() * 1000),
            }

        # No order_id and no exception raised - shouldn't normally reach
        # here since submit_order() raises BrokerUnavailableError in
        # that case, but handled defensively anyway.
        self._write_unknown_pending(order_id, userId, symbol, side, "submit_order returned no brokerOrderId and no exception")
        return self._unknown_pending_result(order_id)

    def _store_order(self, order_id, userId, symbol, side, result):
        try:
            _orders_table().put_item(
                Item={
                    "userId": userId,
                    "orderId": order_id,
                    "symbol": symbol,
                    "side": side,
                    "status": result["status"],
                    "brokerOrderId": result["brokerOrderId"],
                    "mode": "ICICI",
                    "timestamp": int(time.time() * 1000),
                }
            )
        except Exception as e:  # noqa: BLE001
            print(f"Failed to store ICICI order {order_id[:8]}: {e}")

    def _write_unknown_pending(self, order_id, userId, symbol, side, reason):
        try:
            _orders_table().put_item(
                Item={
                    "userId": userId,
                    "orderId": order_id,
                    "symbol": symbol,
                    "side": side,
                    "status": "UNKNOWN_PENDING_REVIEW",
                    "brokerOrderId": None,
                    "mode": "ICICI",
                    "timestamp": int(time.time() * 1000),
                    "reviewReason": reason,
                }
            )
        except Exception as e:  # noqa: BLE001
            print(f"Failed to record UNKNOWN_PENDING_REVIEW for order {order_id[:8]}: {e}")

    def _unknown_pending_result(self, order_id):
        return {
            "orderId": order_id,
            "status": "UNKNOWN_PENDING_REVIEW",
            "fillPrice": None,
            "fillQty": 0,
            "brokerOrderId": None,
            "mode": "ICICI",
            "timestamp": int(time.time() * 1000),
            "reason": "Order outcome could not be confirmed. Manual review required before resubmitting this symbol+side.",
        }

    def reconcile(self, exchange_code: str, order_id: str) -> dict | None:
        """Called by a future reconciliation process (not built in this
        layer) to resolve an UNKNOWN_PENDING_REVIEW or PENDING order by
        looking it up at Breeze via the broker's own order_id."""
        return get_order_detail(exchange_code, order_id)
