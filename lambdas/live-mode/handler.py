"""
LIVE MODE ROUTES REAL ORDERS TO REAL BROKERS.
Not financial advice. Trading involves risk of loss.
Kill switch and duplicate-order filter always enforced.

lambdas/live-mode/handler.py
---------------------------------
POST /settings/mode
GET  /settings/mode

LAYER 9 FIX: added the GET branch below. infra/05-api.yaml has always
wired SettingsModeGetMethod (unauthenticated, used by ModeBanner.jsx
and LiveModeSwitch.jsx to display the current mode) to this exact same
LiveModeFunctionArn - but this handler had no httpMethod branching at
all, so a GET call fell straight into the admin-group check below with
empty claims (no Cognito authorizer ran on an unauthenticated route),
returning 403, then would have gone on to fail JSON-parsing an empty
body as well. This was a genuine, previously-undetected bug: the GET
route existed in infrastructure but had no working code path. Found
while building scripts/e2e_paper_test.py, which depends on reading the
current mode before placing a PAPER order.

Admin group only - enforced in THIS Lambda (defence in depth beyond
whatever API Gateway's Cognito authorizer already confirms about
authentication; group membership is checked here explicitly, not
assumed from the authorizer alone).
Admin-group enforcement applies to POST only - GET is a public,
read-only status check by design (same posture as every other
unauthenticated GET route in this project, e.g. GET /quotes,
GET /signals).

Switches SettingsTable's TradingMode between PAPER and LIVE. Every
switch attempt (successful or blocked by a failed safety check) is
written to AuditLog.
"""

import json
import os
from datetime import datetime, timezone, timedelta

import boto3
from boto3.dynamodb.conditions import Key

from trading_core import safety
import config

SETTINGS_TABLE = os.environ["SETTINGS_TABLE"]
AUDIT_LOG_TABLE = os.environ["AUDIT_LOG_TABLE"]
ORDERS_TABLE = os.environ.get("ORDERS_TABLE", "")

CORS_HEADERS = {
    "Access-Control-Allow-Origin": os.environ.get("CORS_ALLOW_ORIGIN", "*"),
    "Access-Control-Allow-Headers": "Content-Type,Authorization",
    "Access-Control-Allow-Methods": "POST,OPTIONS",
}

SAFETY_CHECKS = ["kill_switch_reachable", "audit_log_writable", "paper_orders_verified", "unlimited_live_acknowledged"]


def _response(status_code: int, body: dict):
    return {"statusCode": status_code, "headers": {**CORS_HEADERS, "Content-Type": "application/json"}, "body": json.dumps(body)}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _check_paper_orders_verified() -> bool:
    """Real implementation of the paper-order verification logic,
    against config.py's named thresholds. Queries OrdersTable's
    symbol-timestamp-index is NOT useful here (it's keyed by symbol,
    not status/date globally) - this does a table Scan filtered by
    mode=PAPER and a timestamp lower bound instead. A Scan is
    acceptable here because this runs only when an admin explicitly
    attempts a LIVE switch (rare, not a hot path), unlike the
    idempotency-check scan flagged elsewhere in this project as a
    scaling concern for the hot order-submission path.

    Returns True if all conditions pass, False otherwise. Any read
    error returns False (fail closed - same posture as every other
    safety-critical check in this codebase).
    """
    if not ORDERS_TABLE:
        print("paper_orders_verified: ORDERS_TABLE env var not set - cannot verify, failing closed")
        return False

    cutoff_ms = int((datetime.now(timezone.utc) - timedelta(days=config.PAPER_VERIFICATION_LOOKBACK_DAYS)).timestamp() * 1000)

    try:
        ddb = boto3.resource("dynamodb")
        orders_table = ddb.Table(ORDERS_TABLE)
        resp = orders_table.scan(
            FilterExpression="#ts >= :cutoff AND #mode = :paper_mode",
            ExpressionAttributeNames={"#ts": "timestamp", "#mode": "mode"},
            ExpressionAttributeValues={":cutoff": cutoff_ms, ":paper_mode": "PAPER"},
        )
        items = resp.get("Items", [])
        # Scan paginates - follow LastEvaluatedKey to see the full window,
        # not just the first page, otherwise this would undercount.
        while "LastEvaluatedKey" in resp:
            resp = orders_table.scan(
                FilterExpression="#ts >= :cutoff AND #mode = :paper_mode",
                ExpressionAttributeNames={"#ts": "timestamp", "#mode": "mode"},
                ExpressionAttributeValues={":cutoff": cutoff_ms, ":paper_mode": "PAPER"},
                ExclusiveStartKey=resp["LastEvaluatedKey"],
            )
            items.extend(resp.get("Items", []))
    except Exception as e:  # noqa: BLE001 - fail closed
        print(f"paper_orders_verified: OrdersTable scan failed: {e} - failing closed")
        return False

    filled = [i for i in items if i.get("status") == "FILLED"]
    disqualifying = [i for i in items if i.get("status") in config.DISQUALIFYING_STATUSES]

    if disqualifying:
        print(f"paper_orders_verified: {len(disqualifying)} disqualifying-status order(s) found in lookback window")
        return False

    if len(filled) < config.MIN_FILLED_PAPER_ORDERS:
        print(f"paper_orders_verified: only {len(filled)} FILLED paper orders, need {config.MIN_FILLED_PAPER_ORDERS}")
        return False

    distinct_days = {datetime.fromtimestamp(int(i["timestamp"]) / 1000, tz=timezone.utc).date() for i in filled if i.get("timestamp")}
    if len(distinct_days) < config.MIN_PAPER_TRADING_DAYS:
        print(f"paper_orders_verified: FILLED orders span only {len(distinct_days)} distinct days, need {config.MIN_PAPER_TRADING_DAYS}")
        return False

    return True


def _run_safety_checks() -> str | None:
    """Returns the name of the first failed check, or None if all pass.

    paper_orders_verified NOW HAS a real implementation
    (_check_paper_orders_verified above), but this function still
    hardcodes a block on it regardless of what that function computes -
    see the module docstring's "STILL BLOCKED BY DESIGN" note. This is
    deliberate: the logic has not been exercised against real AWS
    account data, so it is not yet trusted to gate real-money trading.
    Flip the commented-out block below to actually use
    _check_paper_orders_verified()'s result only after verifying it
    against real Orders/AuditLog data in your own account.
    """
    ddb = boto3.resource("dynamodb")

    # Check 1: kill switch reachable
    try:
        ddb.Table(SETTINGS_TABLE).get_item(Key={"settingKey": "KillSwitch"})
    except Exception:  # noqa: BLE001
        return "kill_switch_reachable"

    # Check 2: audit log writable
    try:
        ddb.Table(AUDIT_LOG_TABLE).put_item(
            Item={"orderId": "LIVE-PREFLIGHT", "timestamp": _now(), "event": "PREFLIGHT_CHECK"}
        )
    except Exception:  # noqa: BLE001
        return "audit_log_writable"

    # Check 3: paper orders verified. Real logic exists
    # (_check_paper_orders_verified) but is intentionally NOT called
    # here yet - see docstring above. Uncomment the two lines below
    # (and remove the hardcoded `return "paper_orders_verified"`) only
    # after verifying the real check against actual account data:
    #
    # if not _check_paper_orders_verified():
    #     return "paper_orders_verified"
    return "paper_orders_verified"

    # Check 4: config acknowledgment (unreachable while check 3 always
    # returns above - left in place for when paper_orders_verified is
    # actually enabled, at which point this becomes reachable again).
    # if not safety.UNLIMITED_LIVE_ACKNOWLEDGED:
    #     return "unlimited_live_acknowledged"
    # return None


def handler(event, context):
    # Same field-lookup pattern as lambdas/settings-auto-execution/handler.py
    # (the other multi-method handler in this project) - kept consistent
    # rather than inventing a slightly different lookup here.
    http_method = event.get("requestContext", {}).get("http", {}).get("method") or event.get("httpMethod", "POST")
    # Default "POST" (not "GET") when the method can't be determined -
    # preserves the admin-gated behavior as the fail-safe default,
    # rather than accidentally exposing the read branch.

    if http_method == "GET":
        # Unauthenticated, read-only - no admin check, no body parsing.
        try:
            ddb = boto3.resource("dynamodb")
            resp = ddb.Table(SETTINGS_TABLE).get_item(Key={"settingKey": "TradingMode"})
            mode = resp.get("Item", {}).get("value", "PAPER")
            # Fail safe toward PAPER if the item is somehow missing -
            # same posture as order-engine's own _resolve_trading_mode().
            return _response(200, {"mode": mode if mode in ("PAPER", "LIVE") else "PAPER"})
        except Exception as e:  # noqa: BLE001 - fail safe, report PAPER rather than erroring
            print(f"GET /settings/mode: SettingsTable read failed: {e} - reporting PAPER (fail-safe)")
            return _response(200, {"mode": "PAPER"})

    claims = event.get("requestContext", {}).get("authorizer", {}).get("claims", {})
    groups_raw = claims.get("cognito:groups", "")
    groups = groups_raw.split(",") if isinstance(groups_raw, str) else groups_raw

    # Enforce admin group in THIS Lambda - defence in depth beyond API
    # Gateway. Applies to POST only - GET already returned above.
    if "admin" not in groups:
        return _response(403, {"error": "Admin group required"})

    try:
        body = json.loads(event.get("body") or "{}")
    except json.JSONDecodeError:
        return _response(400, {"error": "invalid JSON body"})

    target_mode = (body.get("mode") or "").upper()
    if target_mode not in ("PAPER", "LIVE"):
        return _response(400, {"error": "mode must be PAPER or LIVE"})

    ddb = boto3.resource("dynamodb")
    settings = ddb.Table(SETTINGS_TABLE)
    audit = ddb.Table(AUDIT_LOG_TABLE)

    # Switching TO LIVE: run safety checks first.
    if target_mode == "LIVE":
        failed = _run_safety_checks()
        if failed:
            audit.put_item(
                Item={
                    "orderId": f"MODE-SWITCH-BLOCKED-{_now()}",
                    "timestamp": _now(),
                    "event": "MODE_SWITCH_BLOCKED",
                    "failed_check": failed,
                    "userId": claims.get("sub", "unknown"),
                }
            )
            return _response(409, {"error": "Safety check failed", "failed_check": failed})

    settings.put_item(Item={"settingKey": "TradingMode", "value": target_mode, "updatedBy": claims.get("sub", "unknown"), "updatedAt": _now()})

    # Every mode switch (successful) is audited.
    audit.put_item(
        Item={
            "orderId": f"MODE-SWITCH-{_now()}",
            "timestamp": _now(),
            "event": "MODE_SWITCH",
            "from_mode": body.get("current_mode", ""),
            "to_mode": target_mode,
            "userId": claims.get("sub", "unknown"),
            "checks": SAFETY_CHECKS,
        }
    )

    return _response(
        200,
        {
            "mode": target_mode,
            "message": "⚠️ LIVE MODE ACTIVE — real orders will be placed" if target_mode == "LIVE" else "PAPER mode active",
        },
    )
