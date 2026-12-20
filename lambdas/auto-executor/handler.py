"""
LIVE MODE ROUTES REAL ORDERS TO REAL BROKERS.
Not financial advice. Trading involves risk of loss.
Kill switch and duplicate-order filter always enforced.

lambdas/auto-executor/handler.py
--------------------------------------
Auto-executor: routes signals to the order engine for symbols with
AutoExecution#{symbol}=true in SettingsTable. Triggered by DynamoDB
Stream on SignalsTable (INSERT only, same pattern as signal-engine on
PatternsTable).

This is the ONLY path that places orders without a human clicking
confirm. The kill switch and every Risk Guard check still run INSIDE
order-engine - this Lambda has no authority of its own and cannot
bypass any of that; it only builds an order request and invokes
order-engine the same way the API Gateway route would.

Auto-execution is OFF by default per symbol.

FIXES APPLIED (post-Layer-8 review):
  1. India symbols (Breeze/SEBI disallows MARKET orders) are now
     explicitly SKIPPED here, with an AuditLog entry explaining why -
     not silently forwarded to order-engine to fail there. The prior
     version printed a console warning but still invoked order-engine
     anyway; this version never calls the broker path for India at all.
  2. client_order_id is now DERIVED from signal_id (deterministic),
     not a fresh uuid4() per invocation - this makes a retried/duplicate
     Lambda invocation for the SAME signal naturally idempotent at
     order-engine's own idempotency check, instead of generating a new
     random id every time (which would have defeated that protection
     entirely for auto-executed orders).
  3. Stale signals (older than MAX_SIGNAL_AGE_SECONDS) are skipped -
     a DLQ redrive or delayed stream processing should not fire an
     order against a signal that's no longer timely.
  4. Only signals with status=PENDING are processed (matches
     signal-engine's SignalsTable schema, which writes status=PENDING
     on creation - see lambdas/signal-engine/handler.py).
"""

import json
import os
import time

import boto3

import config

ORDER_FUNCTION = os.environ["ORDER_LAMBDA_ARN"]
SETTINGS_TABLE = os.environ["SETTINGS_TABLE"]
AUDIT_LOG_TABLE = os.environ["AUDIT_LOG_TABLE"]


def _write_audit(ddb, order_id: str, status: str, reason: str, symbol: str):
    try:
        ddb.Table(AUDIT_LOG_TABLE).put_item(
            Item={
                "orderId": order_id,
                "timestamp": int(time.time() * 1000),
                "status": status,
                "userId": "AUTO_EXECUTOR",
                "mode": "AUTO_EXECUTOR",
                "symbol": symbol,
                "reason": reason,
            }
        )
    except Exception as e:  # noqa: BLE001 - never let an audit failure block processing of other records
        print(f"AuditLog write failed ({status}) for {symbol}: {e}")


def handler(event, context):
    ddb = boto3.resource("dynamodb")
    lam = boto3.client("lambda")

    for record in event.get("Records", []):
        if record.get("eventName") != "INSERT":
            continue  # defense in depth - FilterCriteria already restricts this upstream

        signal = record["dynamodb"].get("NewImage", {})
        symbol = signal.get("symbol", {}).get("S")
        side = signal.get("side", {}).get("S")
        signal_id = signal.get("signal_id", {}).get("S", "")
        signal_status = signal.get("status", {}).get("S")
        signal_timestamp_raw = signal.get("timestamp", {}).get("S") or signal.get("timestamp", {}).get("N")

        if not symbol or not side or not signal_id:
            print("AutoExecutor skipped a signal record with no symbol/side/signal_id")
            continue

        # --- Only process PENDING signals (matches signal-engine's schema) ---
        if signal_status != "PENDING":
            print(f"AutoExecutor skipped {symbol}: signal status is '{signal_status}', not PENDING")
            continue

        # --- Skip stale signals ---
        try:
            signal_timestamp_ms = int(signal_timestamp_raw)
        except (TypeError, ValueError):
            print(f"AutoExecutor skipped {symbol}: signal has no valid timestamp")
            continue

        age_seconds = (time.time() * 1000 - signal_timestamp_ms) / 1000
        if age_seconds > config.MAX_SIGNAL_AGE_SECONDS:
            _write_audit(
                ddb,
                f"AUTO-STALE-{signal_id}",
                "SKIPPED",
                f"signal is {age_seconds:.0f}s old, exceeds MAX_SIGNAL_AGE_SECONDS={config.MAX_SIGNAL_AGE_SECONDS}",
                symbol,
            )
            print(f"AutoExecutor skipped {symbol}: signal too stale ({age_seconds:.0f}s)")
            continue

        # --- Skip India symbols outright - Breeze/SEBI disallows MARKET
        # orders, and this Lambda only ever builds MARKET orders. Written
        # to AuditLog, not just printed, so this is visible in the same
        # audit trail as every other order decision. ---
        if symbol in config.INDIA_SYMBOLS:
            _write_audit(
                ddb,
                f"AUTO-{signal_id}",
                "SKIPPED",
                "India auto-execution requires LIMIT; not supported",
                symbol,
            )
            print(f"AutoExecutor skipped {symbol}: India auto-execution requires LIMIT; not supported")
            continue

        # Check AutoExecution flag per symbol - fail CLOSED (any read
        # error or missing item means "do not auto-execute").
        try:
            resp = ddb.Table(SETTINGS_TABLE).get_item(Key={"settingKey": f"AutoExecution#{symbol}"})
            setting = resp.get("Item", {})
        except Exception as e:  # noqa: BLE001 - fail closed
            print(f"AutoExecutor settings read failed for {symbol}: {e} - skipping (fail closed)")
            continue

        if not setting.get("enabled", False):
            print(f"AutoExecution disabled for {symbol} - skipping")
            continue

        quantity = int(setting.get("default_quantity", 0) or 0)
        if quantity <= 0:
            print(f"AutoExecution skipped {symbol}: default_quantity not set")
            continue

        # client_order_id derived deterministically from signal_id (not
        # uuid4()) - a retried Lambda invocation for the SAME stream
        # record now produces the SAME client_order_id, so order-engine's
        # own idempotency check (handler.py's _check_idempotency) catches
        # a duplicate attempt instead of silently placing a second order.
        client_order_id = f"auto-{signal_id}"

        order = {
            "symbol": symbol,
            "side": side,
            "quantity": quantity,
            "order_type": "MARKET",
            "client_order_id": client_order_id,
            "source": "AUTO_EXECUTOR",
            "signal_id": signal_id,
        }

        # Invoke order engine synchronously so the result can be logged.
        try:
            result = lam.invoke(
                FunctionName=ORDER_FUNCTION,
                InvocationType="RequestResponse",
                Payload=json.dumps(
                    {
                        "body": json.dumps(order),
                        "source": "AUTO_EXECUTOR",
                        "requestContext": {
                            "authorizer": {
                                "claims": {
                                    "sub": "AUTO_EXECUTOR",
                                    "cognito:groups": "auto-executor",
                                }
                            }
                        },
                    }
                ).encode(),
            )
            resp_payload = json.loads(result["Payload"].read())
            # Log outcome without logging order details (quantity/price
            # are never printed here - only symbol, side, and the HTTP
            # status code order-engine returned).
            print(f"AutoExecutor {symbol} {side}: status={resp_payload.get('statusCode')}")
        except Exception as e:  # noqa: BLE001
            print(f"AutoExecutor invoke failed for {symbol} {side}: {e}")
            _write_audit(ddb, f"AUTO-{signal_id}", "ERROR", f"invoke failed: {e}", symbol)
