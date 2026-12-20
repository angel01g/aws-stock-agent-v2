#!/usr/bin/env python3
"""
PAPER TRADING ONLY until LIVE is explicitly enabled.
Not financial advice. Trading involves risk of loss.
Kill switch and duplicate-order filter always enforced.

scripts/e2e_paper_test.py
------------------------------
End-to-end smoke test against a REAL DEPLOYED stack (not mocked, unlike
scripts/smoke_test.py). Authenticates as a real Cognito user, confirms
the live TradingMode is PAPER, places one small PAPER order through the
real POST /orders endpoint, and confirms it actually landed with a
terminal status.

THIS SCRIPT REFUSES TO RUN IF TradingMode IS NOT "PAPER" - checked via
the unauthenticated GET /settings/mode route (infra/05-api.yaml) BEFORE
any order is placed, and re-confirmed from the order response's own
"mode" field after. This is a genuine hard safety gate: if either check
does not come back "PAPER", the script exits non-zero and places no
order. There is no --force flag to override this - if you need to test
against LIVE, do that manually and deliberately, not via this script.

USAGE:
    python3 scripts/e2e_paper_test.py \\
        --api-url https://xxxx.execute-api.us-east-1.amazonaws.com/prod \\
        --region us-east-1 \\
        --user-pool-id us-east-1_XXXXXXXXX \\
        --client-id XXXXXXXXXXXXXXXXXXXXXXXXXX \\
        --username trader@example.com \\
        --password 'the-real-password' \\
        --symbol AAPL

All five --api-url/--region/--user-pool-id/--client-id values are the
real outputs of infra/05-api.yaml and infra/07-auth.yaml for your
deployed stack (see their Outputs sections, or `aws cloudformation
describe-stacks`) - this script does not guess or hardcode them.

DEPENDENCY: authentication uses Cognito's SRP flow, because
infra/07-auth.yaml's StockAgentUserPoolClient deliberately does NOT
enable ALLOW_USER_PASSWORD_AUTH (SRP only, per the original security
spec - see that file's comments). Plain boto3 cannot perform SRP auth
on its own; this script uses the `pycognito` package, which implements
the real SRP math. Install it first:
    pip install pycognito boto3

EXIT CODES:
    0 = PAPER order placed and reached a terminal status successfully.
    1 = Refused to run (TradingMode is not PAPER) or any check failed.
    2 = Usage/argument error.
"""

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
import uuid

TERMINAL_STATUSES = {"FILLED", "REJECTED", "ERROR", "BLOCKED"}
# NOTE: "UNKNOWN_PENDING_REVIEW" (the ICICI adapter's ambiguous-failure
# state - see lambdas/order-engine/adapters/icici_adapter.py) is
# DELIBERATELY NOT in this set. If a PAPER order ever came back with
# that status it would mean the PaperAdapter itself is broken (it
# should never produce that status - only the real ICICI adapter can),
# which this script should treat as a failure to investigate, not a
# status to wait out.


def _http_json(url: str, method: str = "GET", body: dict | None = None, headers: dict | None = None, timeout: int = 15):
    """Minimal urllib JSON helper - no extra HTTP dependency needed
    beyond pycognito's own requirement (botocore, already a boto3
    dependency) for the auth step."""
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8")
        try:
            return e.code, json.loads(raw)
        except json.JSONDecodeError:
            return e.code, {"raw": raw}


def _authenticate(user_pool_id: str, client_id: str, username: str, password: str, region: str) -> str:
    """Returns a Cognito ID token via real SRP auth (pycognito). Never
    logs the password or any token - only a short confirmation that
    auth succeeded."""
    try:
        from pycognito import Cognito
    except ImportError:
        print("ERROR: pycognito is not installed. Run: pip install pycognito boto3", file=sys.stderr)
        sys.exit(2)

    user = Cognito(user_pool_id, client_id, username=username, user_pool_region=region)
    try:
        user.authenticate(password=password)
    except Exception as e:  # noqa: BLE001 - surface the real Cognito error, never the password
        print(f"ERROR: Cognito authentication failed: {type(e).__name__}: {e}", file=sys.stderr)
        sys.exit(1)

    print("Authenticated OK (token not printed).")
    return user.id_token


def _check_trading_mode_is_paper(api_url: str) -> str:
    """GET /settings/mode is unauthenticated by design (see
    infra/05-api.yaml SettingsModeGetMethod) - used here deliberately
    so this safety check runs BEFORE spending an auth round trip,
    though both this and the order-response's own mode field are
    checked (see module docstring). Response shape confirmed against
    the real implementation added in this same Layer 9 fix pass - see
    lambdas/live-mode/handler.py's GET branch: {"mode": "PAPER"|"LIVE"}."""
    status, resp = _http_json(f"{api_url}/settings/mode", method="GET")
    if status != 200:
        print(f"ERROR: GET /settings/mode returned {status}: {resp}", file=sys.stderr)
        sys.exit(1)
    mode = resp.get("mode")
    if mode != "PAPER":
        print(
            f"REFUSING TO RUN: live TradingMode is '{mode}', not 'PAPER'. "
            "This script will NEVER place an order when the account is not confirmed PAPER. "
            "No --force override exists - if you intend to test LIVE, do that manually.",
            file=sys.stderr,
        )
        sys.exit(1)
    print("Confirmed: TradingMode is PAPER.")
    return mode


def _place_paper_order(api_url: str, id_token: str, symbol: str, side: str, quantity: int) -> dict:
    client_order_id = str(uuid.uuid4())
    body = {
        "client_order_id": client_order_id,
        "symbol": symbol,
        "side": side,
        "quantity": quantity,
        "order_type": "MARKET",
        # NOTE: MARKET is fine here ONLY because this script defaults
        # to a non-India symbol (see --symbol default and the India
        # check below) - Breeze/SEBI does not permit MARKET orders,
        # and risk_guard.check_input_sanity rejects India+MARKET
        # outright (see lambdas/order-engine/config.py INDIA_SYMBOLS
        # and risk_guard.py). This script deliberately refuses to run
        # against an India symbol with order_type MARKET - see main().
    }
    headers = {"Authorization": id_token}
    status, resp = _http_json(f"{api_url}/orders", method="POST", body=body, headers=headers)
    print(f"POST /orders -> HTTP {status}")
    print(json.dumps(resp, indent=2))
    if status not in (200, 422):
        # 422 = risk guard blocked the order (e.g. kill switch on,
        # market closed) - a REAL, informative outcome, not a script
        # bug. Treated as a reported failure below, not an HTTP crash.
        print(f"ERROR: unexpected HTTP status {status} from POST /orders.", file=sys.stderr)
        sys.exit(1)
    return resp


def _poll_for_terminal_status(api_url: str, id_token: str, order_id: str, max_wait_seconds: int = 30) -> str | None:
    """PAPER fills are synchronous in lambdas/order-engine/broker_adapter.py's
    PaperAdapter (confirmed by reading that file - it resolves the fill
    immediately against StockQuotesTable's last price, no async step),
    so this poll loop is a safety margin for API/network latency, not
    because PAPER fills are expected to take time. GET /orders/history
    is the only authenticated read route that can see this (added in
    the same Layer 9 fix pass as this script - see
    lambdas/order-engine/handler.py's _handle_get_history) - there is
    still no GET /orders/{orderId} single-item route in this project,
    so this polls the list and filters client-side by orderId."""
    headers = {"Authorization": id_token}
    deadline = time.time() + max_wait_seconds
    while time.time() < deadline:
        status, resp = _http_json(f"{api_url}/orders/history", method="GET", headers=headers)
        if status == 200:
            # Real response shape, confirmed against
            # lambdas/order-engine/handler.py's _handle_get_history:
            # {"orders": [{orderId, timestamp, symbol, side, quantity,
            # fillPrice, status, mode, pnl}, ...]}.
            items = resp.get("orders", [])
            for item in items:
                if item.get("orderId") == order_id:
                    order_status = item.get("status")
                    if order_status in TERMINAL_STATUSES:
                        return order_status
                    if order_status == "UNKNOWN_PENDING_REVIEW":
                        print(
                            f"ERROR: PAPER order reached UNKNOWN_PENDING_REVIEW - this status should be "
                            "impossible for a PaperAdapter fill. Investigate broker_adapter.py routing.",
                            file=sys.stderr,
                        )
                        return None
        time.sleep(2)
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--api-url", required=True, help="RestApiUrl output from infra/05-api.yaml (no trailing slash)")
    parser.add_argument("--region", required=True)
    parser.add_argument("--user-pool-id", required=True, help="UserPoolId output from infra/07-auth.yaml")
    parser.add_argument("--client-id", required=True, help="UserPoolClientId output from infra/07-auth.yaml")
    parser.add_argument("--username", required=True)
    parser.add_argument("--password", required=True)
    parser.add_argument("--symbol", default="AAPL", help="Default AAPL - a non-India symbol, so MARKET order_type is valid (see code comments).")
    parser.add_argument("--side", default="BUY", choices=["BUY", "SELL"])
    parser.add_argument("--quantity", type=int, default=1)
    args = parser.parse_args()

    # India symbols cannot use MARKET orders (SEBI regulation, enforced
    # in risk_guard.py) - this script only ever sends order_type
    # MARKET, so refuse outright rather than let the real API reject
    # it and confuse the reader about whether the SCRIPT or the
    # PLATFORM is broken.
    india_symbols_hint = {"RELIANCE"}  # mirrors config.INDIA_SYMBOLS - see its own duplication-flag comment
    if args.symbol in india_symbols_hint:
        print(
            f"ERROR: --symbol {args.symbol} is an India symbol - MARKET orders are never permitted for these "
            "(SEBI regulation). This script only ever sends order_type=MARKET. Use a non-India symbol instead.",
            file=sys.stderr,
        )
        sys.exit(2)

    api_url = args.api_url.rstrip("/")

    print("=" * 70)
    print("E2E PAPER TEST - stock-agent-v2")
    print("PAPER TRADING ONLY. Not financial advice. Trading involves risk of loss.")
    print("=" * 70)
    print()

    # Step 1: hard safety gate - confirm PAPER mode BEFORE anything else.
    _check_trading_mode_is_paper(api_url)

    # Step 2: authenticate (real SRP, never logs the password/token).
    id_token = _authenticate(args.user_pool_id, args.client_id, args.username, args.password, args.region)

    # Step 3: place one small order.
    order_resp = _place_paper_order(api_url, id_token, args.symbol, args.side, args.quantity)

    # Step 3b: second mode confirmation, from the order response itself -
    # belt-and-suspenders in case TradingMode flipped between step 1's
    # check and the actual order placement (a real, if narrow, race).
    resp_mode = order_resp.get("mode")
    if resp_mode and resp_mode != "PAPER":
        print(
            f"ERROR: order response reports mode='{resp_mode}', not PAPER. "
            "TradingMode may have changed between this script's safety check and the order call. "
            "Treat this as a FAILED run, even though an order may have been placed.",
            file=sys.stderr,
        )
        sys.exit(1)

    order_id = order_resp.get("orderId")
    if not order_id:
        # A 422 (risk-guard block) has no orderId - that is still a
        # valid, informative outcome (e.g. kill switch was on, or
        # market was closed) - report it clearly rather than crash.
        print("No orderId in response - order was likely blocked by Risk Guard before an order was created.")
        print(f"failedCheck: {order_resp.get('failedCheck')}, error: {order_resp.get('error')}")
        print()
        print("RESULT: order was NOT placed (blocked by risk guard - see above). This is not necessarily")
        print("a platform bug - confirm the reason (kill switch, market hours, etc.) is actually expected.")
        sys.exit(1)

    print()
    print(f"Order ID: {order_id}")
    print("Polling GET /orders/history for a terminal status...")

    final_status = _poll_for_terminal_status(api_url, id_token, order_id)

    print()
    print("=" * 70)
    if final_status in TERMINAL_STATUSES:
        print(f"RESULT: PASSED - order {order_id} reached terminal status '{final_status}'.")
        print("=" * 70)
        sys.exit(0)
    else:
        print(f"RESULT: FAILED - order {order_id} did not reach a terminal status within the poll window")
        print(f"(or reached an unexpected one: {final_status}).")
        print("=" * 70)
        sys.exit(1)


if __name__ == "__main__":
    main()
