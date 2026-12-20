"""
LIVE MODE ROUTES REAL ORDERS TO REAL BROKERS.
Not financial advice. Trading involves risk of loss.
Kill switch and duplicate-order filter always enforced.

lambdas/settings-auto-execution/handler.py
------------------------------------------------
GET  /settings/auto-execution  - any authenticated user (Cognito) may
                                  read current AutoExecution settings
POST /settings/auto-execution  - admin group ONLY may change them

Both routes require the Cognito authorizer at API Gateway (see
infra/05-api.yaml). The admin-group check for POST is additionally
enforced IN THIS LAMBDA (defence in depth, same posture as
lambdas/live-mode/handler.py's admin check), not just assumed from the
authorizer having run.

Every successful POST writes an AuditLog entry recording what changed,
who changed it, and returns the settings via a READ-AFTER-WRITE query
(not just an echo of the request body) so the client always sees the
true stored state, including any symbols it didn't just touch.
"""

import json
import os
import time

import boto3

SETTINGS_TABLE = os.environ["SETTINGS_TABLE"]
AUDIT_LOG_TABLE = os.environ["AUDIT_LOG_TABLE"]
ALLOWED_SYMBOLS = os.environ.get("ALLOWED_SYMBOLS", "AAPL,RELIANCE,VOD,7203,BHP,ASML").split(",")

CORS_HEADERS = {
    "Access-Control-Allow-Origin": os.environ.get("CORS_ALLOW_ORIGIN", "*"),
    "Access-Control-Allow-Headers": "Content-Type,Authorization",
    "Access-Control-Allow-Methods": "GET,POST,OPTIONS",
}


def _response(status_code: int, body: dict):
    return {"statusCode": status_code, "headers": {**CORS_HEADERS, "Content-Type": "application/json"}, "body": json.dumps(body)}


def _read_all_settings(ddb) -> dict:
    """Reads AutoExecution#{symbol} for every allowed symbol and returns
    {symbol: {enabled, default_quantity}}. Missing items default to
    {enabled: False, default_quantity: 0} rather than being omitted, so
    the frontend always has a consistent shape to render."""
    table = ddb.Table(SETTINGS_TABLE)
    settings = {}
    for symbol in ALLOWED_SYMBOLS:
        try:
            resp = table.get_item(Key={"settingKey": f"AutoExecution#{symbol}"})
            item = resp.get("Item", {})
            settings[symbol] = {
                "enabled": bool(item.get("enabled", False)),
                "default_quantity": int(item.get("default_quantity", 0) or 0),
            }
        except Exception as e:  # noqa: BLE001 - one bad read never blocks the others
            print(f"Settings read failed for {symbol}: {e}")
            settings[symbol] = {"enabled": False, "default_quantity": 0}
    return settings


def handler(event, context):
    method = event.get("requestContext", {}).get("http", {}).get("method") or event.get("httpMethod", "GET")
    claims = event.get("requestContext", {}).get("authorizer", {}).get("claims", {})

    if method == "OPTIONS":
        return _response(200, {})

    ddb = boto3.resource("dynamodb")

    # --- GET: any authenticated user may read current settings ---
    if method == "GET":
        return _response(200, {"settings": _read_all_settings(ddb)})

    # --- POST: admin group only ---
    if method == "POST":
        groups_raw = claims.get("cognito:groups", "")
        groups = groups_raw.split(",") if isinstance(groups_raw, str) else groups_raw
        if "admin" not in groups:
            return _response(403, {"error": "Admin group required"})

        try:
            body = json.loads(event.get("body") or "{}")
        except json.JSONDecodeError:
            return _response(400, {"error": "invalid JSON body"})

        symbol = body.get("symbol")
        if symbol not in ALLOWED_SYMBOLS:
            return _response(400, {"error": f"symbol must be one of {ALLOWED_SYMBOLS}"})

        enabled = bool(body.get("enabled", False))
        try:
            default_quantity = int(body.get("default_quantity", 0) or 0)
        except (TypeError, ValueError):
            return _response(400, {"error": "default_quantity must be an integer"})
        if default_quantity < 0:
            return _response(400, {"error": "default_quantity must be >= 0"})

        userId = claims.get("sub", "unknown")
        now_ms = int(time.time() * 1000)

        try:
            ddb.Table(SETTINGS_TABLE).put_item(
                Item={
                    "settingKey": f"AutoExecution#{symbol}",
                    "enabled": enabled,
                    "default_quantity": default_quantity,
                    "updatedBy": userId,
                    "updatedAt": now_ms,
                }
            )
        except Exception as e:  # noqa: BLE001
            return _response(500, {"error": "failed to write setting"})

        # Audit every change - who, what, when.
        try:
            ddb.Table(AUDIT_LOG_TABLE).put_item(
                Item={
                    "orderId": f"AUTOEXEC-SETTING-{symbol}-{now_ms}",
                    "timestamp": now_ms,
                    "status": "SETTING_CHANGED",
                    "userId": userId,
                    "mode": "AUTO_EXECUTION_SETTING",
                    "symbol": symbol,
                    "enabled": enabled,
                    "default_quantity": default_quantity,
                }
            )
        except Exception as e:  # noqa: BLE001 - never block the response on an audit failure
            print(f"AuditLog write failed for auto-execution setting change on {symbol}: {e}")

        # Read-after-write: return the TRUE current state of all symbols,
        # not just an echo of what was just submitted.
        return _response(200, {"settings": _read_all_settings(ddb)})

    return _response(405, {"error": f"method {method} not allowed"})
