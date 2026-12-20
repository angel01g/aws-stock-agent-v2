"""
PAPER TRADING ONLY. Not financial advice.
Trading involves risk of loss.

lambdas/quotes-api/handler.py
--------------------------------
Trigger: API Gateway REST (GET /quotes).

GET /quotes?symbol=X&interval=Y&limit=N
  - symbol: required, must be in ALLOWED_SYMBOLS
  - interval: optional. LAYER 4 LIMITATION - only raw 1-minute data
    exists in StockQuotesTable; any interval other than "1m" (or
    omitted) is accepted but has NO resampling effect yet. Resampling
    to 5m/15m/1h/1d is deferred to a later pass (flagged to the user
    when this layer was scoped) - do not assume this parameter changes
    the returned granularity.
  - limit: optional, default 200, max 500

Returns [{timestamp, open, high, low, close, volume}, ...] newest-last
(chronological order, matching what CandlestickChart.jsx expects).

400 on missing/invalid symbol or invalid limit. 404 on no data found
(not 500 - absence of data is an expected, not exceptional, condition).
"""

import json
import os
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key

dynamodb = boto3.resource("dynamodb")

STOCK_QUOTES_TABLE = os.environ["STOCK_QUOTES_TABLE"]
ALLOWED_SYMBOLS = os.environ.get("ALLOWED_SYMBOLS", "AAPL,RELIANCE,VOD,7203,BHP,ASML").split(",")
DEFAULT_LIMIT = 200
MAX_LIMIT = 500

quotes_table = dynamodb.Table(STOCK_QUOTES_TABLE)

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
    # Never log raw query parameters, even though symbol/interval/limit
    # are not sensitive - sets the pattern consistently across all API
    # Lambdas in this project.
    params = event.get("queryStringParameters") or {}
    symbol = params.get("symbol")
    interval = params.get("interval")  # accepted but not yet used - see docstring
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
        resp = quotes_table.query(
            KeyConditionExpression=Key("symbol").eq(symbol),
            ScanIndexForward=False,  # newest first from DynamoDB
            Limit=limit,
        )
        items = resp.get("Items", [])
    except Exception as e:  # noqa: BLE001
        print(f"DynamoDB query failed: {e}")
        return _response(500, {"error": "internal error"})

    if not items:
        return _response(404, {"error": "no data found for this symbol"})

    items.reverse()  # chronological order for charting

    candles = [
        {
            "timestamp": it["timestamp"],
            "open": it["open"],
            "high": it["high"],
            "low": it["low"],
            "close": it["close"],
            "volume": it.get("volume", 0),
        }
        for it in items
    ]

    return _response(200, {"symbol": symbol, "interval": interval or "1m", "candles": candles})
