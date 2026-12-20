"""
PAPER TRADING ONLY until LIVE mode is explicitly enabled.
Not financial advice. Trading involves risk of loss.
Kill switch and duplicate order filter are always enforced.

lambdas/processor/handler.py
-------------------------------
Trigger: Kinesis (StockPriceStream) event source mapping.

For each decoded OHLCV record:
  1. Writes it to the StockQuotes DynamoDB table (PK=symbol, SK=timestamp).
  2. Pushes a "quote_update" message to connected WebSocket clients
     SUBSCRIBED TO THAT SYMBOL.

LAYER 9 FIX: per-symbol server-side filtering. Previously this pushed
to EVERY connection regardless of what it was subscribed to (a
documented limitation relied on only by the frontend's own
client-side filter in useWebSocket.js). Now filters by each
connection's stored `symbol` attribute (written by
lambdas/ws-connect/handler.py's new "subscribe" route). A connection
with NO symbol attribute yet (e.g. it connected but the subscribe
message hasn't arrived/processed yet, or predates this fix) is still
sent every quote - same as the old behavior - so there is no silent
gap during the moment between $connect and the client's subscribe
message actually landing.

A malformed/unprocessable record is logged and skipped rather than
failing the whole batch - one bad record should never block the rest of
the batch or cause endless Kinesis retries.
"""

import base64
import json
import os
import time

import boto3
from botocore.exceptions import ClientError

import config

dynamodb = boto3.resource("dynamodb")

STOCK_QUOTES_TABLE = os.environ["STOCK_QUOTES_TABLE"]
WS_CONNECTIONS_TABLE = os.environ["WS_CONNECTIONS_TABLE"]
WEBSOCKET_API_ENDPOINT = os.environ.get("WEBSOCKET_API_ENDPOINT", "")

quotes_table = dynamodb.Table(STOCK_QUOTES_TABLE)
connections_table = dynamodb.Table(WS_CONNECTIONS_TABLE)

_apigw_client = None


def _get_apigw_management_client():
    global _apigw_client
    if _apigw_client is None and WEBSOCKET_API_ENDPOINT:
        _apigw_client = boto3.client(
            "apigatewaymanagementapi", endpoint_url=WEBSOCKET_API_ENDPOINT
        )
    return _apigw_client


def _decode_record(kinesis_record) -> dict:
    raw = base64.b64decode(kinesis_record["kinesis"]["data"])
    return json.loads(raw)


def _write_quote(quote: dict):
    quotes_table.put_item(
        Item={
            "symbol": quote["symbol"],
            "timestamp": str(quote["timestamp"]),
            "market": quote.get("market", ""),
            "region": quote.get("region", ""),
            "open": str(quote["open"]),
            "high": str(quote["high"]),
            "low": str(quote["low"]),
            "close": str(quote["close"]),
            "volume": quote["volume"],
            "previous_close": str(quote.get("previous_close", 0)),
            "change": str(quote.get("change", 0)),
            "percent_change": str(quote.get("percent_change", 0)),
            "currency": quote.get("currency", ""),
            "exchange": quote.get("exchange", ""),
            "expiry": quote.get("expiry", int(time.time()) + 7 * 24 * 3600),
        }
    )


def _broadcast_to_websockets(quote: dict):
    client = _get_apigw_management_client()
    if client is None:
        return

    target_symbol = quote.get("symbol")
    message = json.dumps({"type": "quote_update", "data": quote}).encode("utf-8")

    scan_kwargs = {}
    while True:
        resp = connections_table.scan(**scan_kwargs)
        for item in resp.get("Items", []):
            # Filter: only push to a connection whose stored symbol
            # matches this quote's symbol, OR to a connection with no
            # symbol recorded yet - see module docstring for why the
            # no-symbol case still gets everything (no gap between
            # $connect and a subscribe message landing).
            conn_symbol = item.get("symbol")
            if conn_symbol is not None and conn_symbol != target_symbol:
                continue
            connection_id = item["connectionId"]
            try:
                client.post_to_connection(ConnectionId=connection_id, Data=message)
            except ClientError as e:
                if e.response["Error"]["Code"] == "GoneException":
                    # Only this table/item is ever deleted here - see the
                    # scoped DeleteItem permission in 02-iam-roles.yaml.
                    connections_table.delete_item(Key={"connectionId": connection_id})
                else:
                    print(f"WS push error for connection: {e}")
        if "LastEvaluatedKey" not in resp:
            break
        scan_kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]


def handler(event, context):
    processed = 0
    errors = []

    for record in event.get("Records", []):
        try:
            quote = _decode_record(record)
            _write_quote(quote)
            _broadcast_to_websockets(quote)
            processed += 1
        except Exception as e:  # noqa: BLE001 - isolate bad records, don't fail the batch
            errors.append(str(e))
            print(f"Error processing record: {e}")

    result = {"processed": processed, "errors": errors}
    print(json.dumps(result))
    return result
