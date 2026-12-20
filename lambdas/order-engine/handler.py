"""
PAPER TRADING ONLY until LIVE is explicitly enabled.
Not financial advice. Trading involves risk of loss.
Kill switch and duplicate-order filter always enforced.

lambdas/order-engine/handler.py
------------------------------------
Trigger: API Gateway POST /orders (Cognito authorizer - see
infra/05-api.yaml StockAgentAuthorizer).

userId is read ONLY from the verified Cognito JWT claims
(event["requestContext"]["authorizer"]["claims"]["sub"]) - never from
the request body, so a client cannot spoof another user's identity by
sending a different userId in the payload.

LOGGING: orderId, symbol, side, and outcome are safe to log. quantity,
price, userId (beyond a short prefix), and the JWT token itself are
NEVER logged, and the full request body is never logged either.

LAYER 9 FIX: added real routing + GET /orders/history (previously
wired in infra/05-api.yaml but with no working code path here at all -
every request, regardless of method/path, fell into the order-placement
logic below and would 400 on a GET with no client_order_id in its
empty body. Flagged since Layer 5's self-review and in both
frontend/src/components/OrderHistory.jsx's and AuditPanel.jsx's own
code comments ("Same backend-handler gap... the route exists in
infra/05-api.yaml but lambdas/order-engine/handler.py only implements
POST /orders"). GET /orders/audit now has a real implementation too
(_handle_get_audit) - admin-only (checked via Cognito claims here,
same defence-in-depth posture as every other admin route in this
project), backed by a Scan over AuditLogTable since that table has no
GSI and is keyed by orderId+timestamp only (no userId, no way to
Query "recent entries across all orders" by any key). Scan is the same
accepted pattern already used by lambdas/live-mode/handler.py's
_check_paper_orders_verified - admin-triggered, rare, not a hot path.

⚠️ DATA GAP, not fixed here: AuditLogTable entries NEVER contain
symbol/side/quantity (confirmed by reading _write_audit's actual
Item construction and every broker_result shape that feeds it as
"extra") - only orderId/timestamp/status/userId/mode/results. This
endpoint returns those three fields as null rather than silently
joining against OrdersTable per entry (a real design choice with real
cost - N extra reads per audit page - that needs an explicit decision,
not something to assume as part of adding read access). See
README.md Known Limitations.

LAYER 8 UPDATE: _resolve_trading_mode() now reads the REAL TradingMode
from SettingsTable (set by lambdas/live-mode/handler.py) instead of a
Layer 5 placeholder expression that was always "PAPER" regardless of
config - that was a real bug fixed in this layer, not a style change.
"""

import json
import os
import time
import uuid
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key

import config
import risk_guard
from broker_adapter import get_adapter

dynamodb = boto3.resource("dynamodb")

ORDERS_TABLE = os.environ["ORDERS_TABLE"]
AUDIT_LOG_TABLE = os.environ["AUDIT_LOG_TABLE"]

orders_table = dynamodb.Table(ORDERS_TABLE)
audit_log_table = dynamodb.Table(AUDIT_LOG_TABLE)

CORS_HEADERS = {
    "Access-Control-Allow-Origin": os.environ.get("CORS_ALLOW_ORIGIN", "*"),
    "Access-Control-Allow-Headers": "Content-Type,Authorization",
    "Access-Control-Allow-Methods": "POST,OPTIONS",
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


def _get_user_id(event: dict) -> str | None:
    claims = event.get("requestContext", {}).get("authorizer", {}).get("claims", {})
    return claims.get("sub")


def _write_audit(order_id: str, status: str, userId: str, mode: str, extra: dict | None = None):
    """Audit write failures are logged but NEVER raised - a failed audit
    write must not block the order response (per spec). orderId/status
    are logged; userId is truncated to 8 chars in any log line."""
    now_ms = int(time.time() * 1000)
    item = {
        "orderId": order_id,
        "timestamp": now_ms,
        "status": status,
        "userId": userId,
        "mode": mode,
    }
    if extra:
        item.update(_to_decimal_safe(extra))
    try:
        audit_log_table.put_item(Item=item)
    except Exception as e:  # noqa: BLE001 - never block the order response on an audit failure
        print(f"AuditLog write failed for order {order_id[:8]} status={status}: {e}")


def _to_decimal_safe(d: dict) -> dict:
    """⚠️ KNOWN GAP (found while writing real unit tests per the
    post-Layer-8 review): a bare float INSIDE A LIST is NOT converted -
    only list items that are themselves dicts get recursed into. A
    list containing a raw float (e.g. [1.5, 2.5]) passed through this
    function will still contain Python floats afterward, which
    boto3's DynamoDB put_item REJECTS at the actual write
    (TypeError: Float types are not supported). Not currently
    triggered by any real call site in this file (check_result["results"]
    is a list of dicts with string/bool fields, no bare floats), but
    flagging this as a latent bug for whoever adds the next audit
    payload with numeric list contents."""
    out = {}
    for k, v in d.items():
        if isinstance(v, float):
            out[k] = Decimal(str(v))
        elif isinstance(v, dict):
            out[k] = _to_decimal_safe(v)
        elif isinstance(v, list):
            out[k] = [
                _to_decimal_safe(x) if isinstance(x, dict) else (Decimal(str(x)) if isinstance(x, float) else x)
                for x in v
            ]
        else:
            out[k] = v
    return out


def _resolve_trading_mode() -> str:
    """Layer 8 FIX: the Layer 5 placeholder here used to be
    `config.PAPER_MODE_DEFAULT and "PAPER" or "PAPER"`, which is ALWAYS
    "PAPER" regardless of config.PAPER_MODE_DEFAULT's actual value - a
    real bug that silently blocked LIVE mode from ever being reachable
    even after broker_adapter.get_adapter() gained real LIVE routing
    in this layer. Fixed to read the actual TradingMode set by
    lambdas/live-mode/handler.py. Any read failure fails SAFE (returns
    PAPER), never LIVE - an order engine that can't confirm the
    current mode must never guess LIVE."""
    try:
        resp = dynamodb.Table(os.environ["SETTINGS_TABLE"]).get_item(Key={"settingKey": "TradingMode"})
        value = resp.get("Item", {}).get("value")
        return "LIVE" if value == "LIVE" else "PAPER"
    except Exception:  # noqa: BLE001 - fail safe, never fail toward LIVE
        return "PAPER"


def _check_idempotency(client_order_id: str) -> dict | None:
    """If an order with this client_order_id already exists, return its
    stored result instead of placing a new one. Scans the GSI-less
    OrdersTable by scanning recent items is too slow at scale - this
    does a targeted scan filter on clientOrderId since OrdersTable's
    primary/GSI keys don't include it. For a higher-volume system,
    clientOrderId should become its own GSI; flagged here rather than
    silently accepting a design that won't scale well."""
    try:
        resp = orders_table.scan(
            FilterExpression="clientOrderId = :coid",
            ExpressionAttributeValues={":coid": client_order_id},
            Limit=1,
        )
    except Exception as e:  # noqa: BLE001
        print(f"Idempotency check failed: {e}")
        return None  # fall through to normal processing rather than blocking on this specific failure
    items = resp.get("Items", [])
    return items[0] if items else None


def _handle_place_order(event):
    """POST /orders - the original, unchanged order-placement logic."""
    userId = _get_user_id(event)
    if not userId:
        return _response(401, {"error": "unauthenticated"})

    try:
        body = json.loads(event.get("body") or "{}")
    except json.JSONDecodeError:
        return _response(400, {"error": "invalid JSON body"})

    client_order_id = body.get("client_order_id")
    if not client_order_id:
        return _response(400, {"error": "client_order_id is required"})

    # --- Idempotency check ---
    existing = _check_idempotency(client_order_id)
    if existing:
        return _response(
            200,
            {
                "orderId": existing.get("orderId"),
                "status": existing.get("status"),
                "fillPrice": existing.get("fillPrice"),
                "fillQty": existing.get("quantity"),
                "mode": existing.get("mode"),
                "idempotent": True,
            },
        )

    order = {
        "symbol": body.get("symbol"),
        "side": body.get("side"),
        "quantity": body.get("quantity"),
        "order_type": body.get("order_type"),
        "limit_price": body.get("limit_price"),
        "client_order_id": client_order_id,
        "userId": userId,
    }

    order_id = str(uuid.uuid4())
    mode = _resolve_trading_mode()

    try:
        # 1-2. Received
        _write_audit(order_id, "RECEIVED", userId, mode)

        # 3. Risk checks (last_price resolved inside PaperAdapter for
        # PAPER mode fills; for the risk check itself we pass None and
        # let check_max_order_value fall back to limit_price if present -
        # a MARKET order with no cap configured simply skips that check).
        last_price = float(order["limit_price"]) if order.get("limit_price") else None
        check_result = risk_guard.run_all_checks(order, userId, last_price)

        # 4. Audit the check results
        _write_audit(order_id, "RISK_CHECKED", userId, mode, {"results": check_result["results"]})

        # 5. Blocked
        if not check_result["passed"]:
            _write_audit(order_id, "BLOCKED", userId, mode, {"reason": check_result["reason"]})
            print(f"Order {order_id[:8]} BLOCKED: {order['symbol']} {order['side']} - {check_result['failed_check']}")
            return _response(422, {"error": check_result["reason"], "failedCheck": check_result["failed_check"]})

        # 6. Execute
        # market is derived from config.MARKET_HOURS' exchange field (the
        # only existing symbol->exchange mapping in this project) rather
        # than inventing a second one - get_adapter() needs it to decide
        # US-symbol routing to Alpaca (Layer 6) vs everything else.
        market = config.MARKET_HOURS.get(order["symbol"], {}).get("exchange")
        adapter = get_adapter(mode, market, order["symbol"])
        order["userId"] = userId
        order["orderId"] = order_id
        order["mode"] = mode  # so adapters (e.g. icici_adapter.py) can label results with the real current mode, not a guess
        broker_result = adapter.execute_order(order)

        # 7. Audit the broker response
        _write_audit(order_id, broker_result.get("status", "UNKNOWN"), userId, mode, broker_result)

        print(f"Order {order_id[:8]} {broker_result.get('status')}: {order['symbol']} {order['side']}")

        # 8. Return
        return _response(200, broker_result)

    except Exception as e:  # noqa: BLE001
        print(f"Unhandled error processing order {order_id[:8]}: {e}")
        _write_audit(order_id, "ERROR", userId, mode, {"error": "internal error"})
        return _response(500, {"error": "internal error"})


def _handle_get_history(event):
    """GET /orders/history - returns the authenticated user's recent
    orders, newest first. Response shape matches what
    frontend/src/components/OrderHistory.jsx already expects
    (confirmed by reading that file): {"orders": [{orderId, timestamp,
    symbol, side, quantity, fillPrice, status, mode, pnl}, ...]}.

    Query (not Scan) on OrdersTable's own hash key (userId) - no GSI
    needed for this access pattern, unlike the clientOrderId
    idempotency check elsewhere in this file, which genuinely has no
    key to Query on and is flagged separately as a scaling concern.

    pnl is always returned as null - no field anywhere in this
    project computes a realized/unrealized P&L per order (OrdersTable
    has no such column - confirmed by reading broker_adapter.py's
    actual put_item calls). Returning null here is honest about that
    gap rather than fabricating a number; the frontend already
    handles `o.pnl == null` as "—".
    """
    userId = _get_user_id(event)
    if not userId:
        return _response(401, {"error": "unauthenticated"})

    params = event.get("queryStringParameters") or {}
    try:
        limit = int(params.get("limit", 50))
        if limit <= 0 or limit > 200:
            raise ValueError
    except (TypeError, ValueError):
        return _response(400, {"error": "limit must be an integer between 1 and 200"})

    try:
        resp = orders_table.query(
            KeyConditionExpression=Key("userId").eq(userId),
            ScanIndexForward=False,  # newest first
            Limit=limit,
        )
        items = resp.get("Items", [])
    except Exception as e:  # noqa: BLE001
        print(f"OrdersTable query failed for history: {e}")
        return _response(500, {"error": "internal error"})

    orders = [
        {
            "orderId": it.get("orderId"),
            "timestamp": it.get("timestamp"),
            "symbol": it.get("symbol"),
            "side": it.get("side"),
            "quantity": it.get("quantity"),
            "fillPrice": it.get("fillPrice"),
            "status": it.get("status"),
            "mode": it.get("mode"),
            "pnl": None,
        }
        for it in items
    ]
    return _response(200, {"orders": orders})


def _lookup_order_for_audit(user_id: str | None, order_id: str | None) -> dict | None:
    """GetItem (not Scan/Query) against OrdersTable using the exact
    {userId, orderId} composite key an audit entry already carries -
    this is a single targeted key lookup, not a table scan, so the
    N-extra-reads cost per audit page is N GetItems (cheap, not N
    scans). Returns None on any failure or miss - a join failure must
    never break the whole audit page, only that one entry's
    symbol/side/quantity stay null."""
    if not user_id or not order_id:
        return None
    try:
        resp = orders_table.get_item(Key={"userId": user_id, "orderId": order_id})
        return resp.get("Item")
    except Exception as e:  # noqa: BLE001
        print(f"Audit join: OrdersTable lookup failed for order: {e}")
        return None


def _handle_get_audit(event):
    """GET /orders/audit - admin-only. Response shape matches what
    frontend/src/components/AuditPanel.jsx already expects (confirmed
    by reading that file): {"entries": [{orderId, timestamp, status,
    userId, mode, symbol, side, quantity, results}, ...]}.

    Admin-group enforcement happens HERE, in addition to whatever API
    Gateway's Cognito authorizer already confirms about authentication -
    same defence-in-depth posture as lambdas/live-mode/handler.py's
    POST branch and lambdas/settings-auto-execution/handler.py's write
    path. A non-admin authenticated user gets 403, not audit data.

    Uses a Scan (not Query) because AuditLogTable has no GSI and is
    keyed by orderId+timestamp only - there is no key to Query "most
    recent entries across all orders" by. Scan is bounded by `limit`
    (default 100, max 500) and is the same accepted pattern as
    lambdas/live-mode/handler.py's _check_paper_orders_verified -
    admin-triggered, rare, not a hot path.

    LAYER 9 FIX 5: symbol/side/quantity are now backfilled via a
    per-entry GetItem join against OrdersTable (_lookup_order_for_audit),
    using the {userId, orderId} composite key every audit entry already
    carries - a real key lookup, not a second Scan. This is a genuine
    N-extra-reads cost (one GetItem per audit entry returned, up to
    `limit`) - acceptable here because this route is admin-only, rare,
    and already bounded to at most 500 entries per call. A RECEIVED or
    RISK_CHECKED audit entry written for an order that was later
    BLOCKED before ever reaching broker_adapter.py will still find a
    matching OrdersTable row ONLY if that order eventually got far
    enough to be written there (PaperAdapter.execute_order is the only
    OrdersTable writer in this file's flow) - a BLOCKED order never
    reaches that point, so its audit entries will still show null
    symbol/side/quantity. That is correct, not a join bug: the data
    genuinely does not exist for an order that was never placed.
    """
    claims = event.get("requestContext", {}).get("authorizer", {}).get("claims", {})
    groups_raw = claims.get("cognito:groups", "")
    groups = groups_raw.split(",") if isinstance(groups_raw, str) else groups_raw
    if "admin" not in groups:
        return _response(403, {"error": "Admin group required"})

    params = event.get("queryStringParameters") or {}
    try:
        limit = int(params.get("limit", 100))
        if limit <= 0 or limit > 500:
            raise ValueError
    except (TypeError, ValueError):
        return _response(400, {"error": "limit must be an integer between 1 and 500"})

    try:
        resp = audit_log_table.scan(Limit=limit)
        items = resp.get("Items", [])
    except Exception as e:  # noqa: BLE001
        print(f"AuditLogTable scan failed: {e}")
        return _response(500, {"error": "internal error"})

    # Newest first - Scan has no inherent order, so sort client-side.
    items.sort(key=lambda it: it.get("timestamp", 0), reverse=True)

    entries = []
    for it in items:
        order_id = it.get("orderId")
        user_id = it.get("userId")
        matched_order = _lookup_order_for_audit(user_id, order_id)
        entries.append(
            {
                "orderId": order_id,
                "timestamp": it.get("timestamp"),
                "status": it.get("status"),
                "userId": user_id,
                "mode": it.get("mode"),
                # Backfilled via GetItem join when the order actually
                # reached OrdersTable - null otherwise (e.g. BLOCKED
                # orders, which never get that far - see docstring).
                "symbol": matched_order.get("symbol") if matched_order else None,
                "side": matched_order.get("side") if matched_order else None,
                "quantity": matched_order.get("quantity") if matched_order else None,
                "results": it.get("results"),
            }
        )
    return _response(200, {"entries": entries})


def handler(event, context):
    # Same field-lookup pattern as lambdas/settings-auto-execution/handler.py
    # and lambdas/live-mode/handler.py (Layer 9 fix) - kept consistent.
    http_method = event.get("requestContext", {}).get("http", {}).get("method") or event.get("httpMethod", "POST")
    # infra/05-api.yaml's RestApi is AWS::ApiGateway::RestApi (REST API
    # v1, not HTTP API v2) - its AWS_PROXY event always carries a
    # top-level "resource" (e.g. "/orders/history"), not a nested
    # requestContext.http.path. "path" is kept as a second fallback only.
    path = event.get("resource") or event.get("path", "")

    if http_method == "GET" and path.rstrip("/").endswith("/orders/history"):
        return _handle_get_history(event)

    if http_method == "GET" and path.rstrip("/").endswith("/orders/audit"):
        return _handle_get_audit(event)

    # Default: POST /orders (or any unrecognized method/path) goes to
    # the original order-placement logic, preserving prior behavior
    # for the one route this handler always supported.
    return _handle_place_order(event)
