"""
PAPER TRADING ONLY until LIVE is explicitly enabled.
Not financial advice. Trading involves risk of loss.
Kill switch and duplicate order filter are always enforced.

lambdas/ws-connect/handler.py
---------------------------------
Trigger: API Gateway WebSocket API - $connect, $disconnect, subscribe,
and $default routes (infra/18-websocket-api.yaml).

$connect: writes {connectionId, expiry} to WsConnectionsTable. No
symbol yet - the client sets that via the "subscribe" route below,
right after the connection opens (matching useWebSocket.js's own
onopen handler, which sends {"action":"subscribe","symbol":...}
immediately).

subscribe: PER-SYMBOL FILTERING FIX (this layer's main addition).
Updates the connection's existing row with the requested symbol via
UpdateItem (not a new PutItem - the row from $connect must already
exist). Routed here, not to $default, because
infra/18-websocket-api.yaml's RouteSelectionExpression is
"$request.body.action" - a {"action":"subscribe",...} message's route
key literally evaluates to "subscribe", confirmed against that
template before assuming otherwise.

No validation against a symbol allow-list blocks an unrecognized
value here - this Lambda has no safety-critical reason to reject one;
processor.py's filtered broadcast simply never matches an invalid
symbol against any real quote, so the connection receives nothing
rather than erroring. KNOWN_SYMBOLS below exists only for an
informational log line, not an enforcement gate.

$default: catches any WebSocket message whose "action" value doesn't
match "subscribe" (or has no "action" field at all) - logged for
visibility rather than silently dropped. Without this route, an
unrecognized message would have had no route to match at all under
this API's RouteSelectionExpression, which would itself be a silent
failure mode.

$disconnect: deletes the connection's row outright (orderly cleanup),
in addition to processor.py's existing reactive
GoneException-triggered delete (a client that disconnects uncleanly
still gets pruned there).

TTL (expiry, same attribute as WsConnectionsTable's existing
TimeToLiveSpecification) is set generously on $connect as a backstop
for the case where $disconnect itself never fires (e.g. a Lambda cold
start failure) - without it, a connection could leak in the table
indefinitely with only the reactive GoneException path to ever catch
it. Refreshed on subscribe too, since that is real, recent activity
from a still-live connection.
"""

import json
import os
import time

import boto3
from botocore.exceptions import ClientError

WS_CONNECTIONS_TABLE = os.environ["WS_CONNECTIONS_TABLE"]

# Informational only (see subscribe handler's own comment above) -
# mirrors order-engine/config.py's ALLOWED_SYMBOLS, but intentionally
# NOT imported from there (this Lambda has no dependency on
# order-engine's package layout). This is a THIRD place an
# equivalent symbol list now lives in this project, alongside
# order-engine/config.py and frontend/src/config.js - an existing,
# already-flagged duplication pattern (see order-engine/config.py's
# own INDIA_SYMBOLS duplication note), extended by one more here
# rather than newly introduced.
KNOWN_SYMBOLS = {"AAPL", "RELIANCE", "VOD", "7203", "BHP", "ASML"}

# Generous backstop - not the primary cleanup path ($disconnect and
# processor's own GoneException handling are). 24 hours is far longer
# than any real WebSocket connection should live unattended, but short
# enough that a leaked row does not linger for days.
CONNECTION_TTL_SECONDS = 24 * 3600

dynamodb = boto3.resource("dynamodb")
connections_table = dynamodb.Table(WS_CONNECTIONS_TABLE)


def _handle_connect(connection_id: str) -> dict:
    connections_table.put_item(
        Item={
            "connectionId": connection_id,
            "expiry": int(time.time()) + CONNECTION_TTL_SECONDS,
        }
    )
    return {"statusCode": 200, "body": "connected"}


def _handle_disconnect(connection_id: str) -> dict:
    # Orderly cleanup. A failure here is logged, not raised - API
    # Gateway does not retry $disconnect, and the connection is gone
    # either way; processor.py's reactive GoneException path remains
    # as a backstop if this delete is ever missed.
    try:
        connections_table.delete_item(Key={"connectionId": connection_id})
    except Exception as e:  # noqa: BLE001
        print(f"$disconnect cleanup failed for a connection: {e}")
    return {"statusCode": 200, "body": "disconnected"}


def _handle_subscribe(connection_id: str, event: dict) -> dict:
    try:
        body = json.loads(event.get("body") or "{}")
    except json.JSONDecodeError:
        return {"statusCode": 400, "body": "invalid JSON body"}

    symbol = body.get("symbol")
    if not symbol or not isinstance(symbol, str):
        return {"statusCode": 400, "body": "symbol is required"}

    if symbol not in KNOWN_SYMBOLS:
        # Informational only - see module docstring. Still accepted
        # and stored; processor.py will simply never match it against
        # a real quote.
        print(f"subscribe: symbol not in KNOWN_SYMBOLS (accepted anyway): {symbol}")

    try:
        # UpdateItem, not PutItem - this must not create a new row for
        # a connectionId that $connect never wrote (would indicate a
        # genuinely out-of-order event, which should surface as an
        # error, not a silently-created phantom connection row).
        connections_table.update_item(
            Key={"connectionId": connection_id},
            UpdateExpression="SET symbol = :s, expiry = :e",
            ConditionExpression="attribute_exists(connectionId)",
            ExpressionAttributeValues={
                ":s": symbol,
                ":e": int(time.time()) + CONNECTION_TTL_SECONDS,
            },
        )
    except ClientError as e:
        # Same pattern as lambdas/order-engine/adapters/icici_adapter.py's
        # own ConditionalCheckFailedException handling - inspect the
        # real error code via ClientError, not a resource-level
        # exception attribute, for consistency with how this project
        # already does it everywhere else.
        if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
            print("subscribe: no existing connection row for this connectionId - $connect may not have run")
            return {"statusCode": 404, "body": "connection not found - reconnect"}
        print(f"subscribe: UpdateItem failed: {e}")
        return {"statusCode": 500, "body": "internal error"}
    except Exception as e:  # noqa: BLE001
        print(f"subscribe: UpdateItem failed: {e}")
        return {"statusCode": 500, "body": "internal error"}

    return {"statusCode": 200, "body": f"subscribed to {symbol}"}


def _handle_default(event: dict) -> dict:
    # Visibility only - never errors, since an unrecognized message
    # from a client should not tear down the connection.
    route_key = event.get("requestContext", {}).get("routeKey", "")
    print(f"$default: unrecognized route/action (routeKey={route_key}) - message ignored, connection stays open")
    return {"statusCode": 200, "body": "unrecognized action"}


def handler(event, context):
    route_key = event.get("requestContext", {}).get("routeKey", "")
    connection_id = event.get("requestContext", {}).get("connectionId")

    if not connection_id:
        # Should not happen for a real WebSocket API Gateway event -
        # fail loudly rather than silently doing nothing.
        return {"statusCode": 400, "body": "missing connectionId"}

    if route_key == "$connect":
        return _handle_connect(connection_id)
    if route_key == "$disconnect":
        return _handle_disconnect(connection_id)
    if route_key == "subscribe":
        return _handle_subscribe(connection_id, event)

    # $default and anything else land here.
    return _handle_default(event)
