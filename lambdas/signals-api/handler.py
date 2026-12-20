"""
PAPER TRADING ONLY. Not financial advice.
Trading involves risk of loss.

lambdas/signals-api/handler.py
----------------------------------
Trigger: API Gateway REST (GET /signals).

GET /signals?symbol=X&limit=N
  - symbol: required, must be in ALLOWED_SYMBOLS
  - limit: optional, default 50, max 200

Returns [{timestamp, signal_id, side, rule_name, confidence,
ai_reasoning, indicator_values}, ...] newest-first (matches
SignalHistory.jsx's expected ordering for a scrolling table).

400 on missing/invalid symbol. 404 on no signals found (not 500).
"""

import json
import os
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key

dynamodb = boto3.resource("dynamodb")

SIGNALS_TABLE = os.environ["SIGNALS_TABLE"]
ALLOWED_SYMBOLS = os.environ.get("ALLOWED_SYMBOLS", "AAPL,RELIANCE,VOD,7203,BHP,ASML").split(",")
DEFAULT_LIMIT = 50
MAX_LIMIT = 200

signals_table = dynamodb.Table(SIGNALS_TABLE)

CORS_HEADERS = {
    "Access-Control-Allow-Origin": os.environ.get("CORS_ALLOW_ORIGIN", "*"),
    "Access-Control-Allow-Headers": "Content-Type,Authorization",
    "Access-Control-Allow-Methods": "GET,OPTIONS",
}


class DecimalEncoder(json.JSONEncoder):
    def default(self, o):
        if isinstance(o, Decimal):
            return float(o)
        return super().default(o)


def _response(status_code: int, body: dict):
    return {
        "statusCode": status_code,
        "headers": {**CORS_HEADERS, "Content-Type": "application/json"},
        "body": json.dumps(body, cls=DecimalEncoder),
    }


def handler(event, context):
    # Never log raw query parameters - same pattern as quotes-api.
    params = event.get("queryStringParameters") or {}
    symbol = params.get("symbol")
    limit_raw = params.get("limit")

    if not symbol:
        return _response(400, {"error": "symbol is required"})

    if symbol not in ALLOWED_SYMBOLS:
        return _response(400, {"error": "symbol is not in the allowed list"})

    try:
        limit = int(limit_raw) if limit_raw else DEFAULT_LIMIT
        if limit <= 0 or limit > MAX_LIMIT:
            raise ValueError
    except (TypeError, ValueError):
        return _response(400, {"error": f"limit must be an integer between 1 and {MAX_LIMIT}"})

    try:
        resp = signals_table.query(
            KeyConditionExpression=Key("symbol").eq(symbol),
            ScanIndexForward=False,  # newest first
            Limit=limit,
        )
        items = resp.get("Items", [])
    except Exception as e:  # noqa: BLE001
        print(f"DynamoDB query failed: {e}")
        return _response(500, {"error": "internal error"})

    if not items:
        return _response(404, {"error": "no signals found for this symbol"})

    signals = [
        {
            "timestamp": it["timestamp"],
            "signal_id": it.get("signal_id"),
            "side": it.get("side"),
            "rule_name": it.get("rule_name"),
            "confidence": it.get("confidence"),
            "ai_reasoning": it.get("ai_reasoning"),
            "indicator_values": it.get("indicator_values", {}),
        }
        for it in items
    ]

    return _response(200, {"symbol": symbol, "signals": signals})
