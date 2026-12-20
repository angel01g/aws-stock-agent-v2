# Rollback & Emergency Procedures

> ⚠️ PAPER TRADING ONLY until LIVE mode is explicitly enabled by an admin.
> Not financial advice. Trading involves risk of loss.
> Kill switch and duplicate-order filter are always enforced.

This document covers the four emergency procedures asked for directly:
**kill switch**, **force PAPER**, **disable auto-execution**, and
**release a stuck `UNKNOWN_PENDING_REVIEW` order and its lock**. Each
procedure lists the fastest path (UI, if available) and the AWS CLI
fallback for when the UI itself is unreachable.

All actions below write to `AuditLog` automatically via the Lambda code
paths they go through - CLI-based DynamoDB writes directly to
`SettingsTable` do **not** themselves write an audit entry (only the
Lambda handlers do that), so prefer the UI/API path when it's
reachable, and manually note the CLI fallback's time/reason somewhere
if you have to use it.

---

## 1. Kill switch (stop ALL orders immediately)

**Fastest path — UI:** Click the "Kill Switch" button in the app
header (`KillSwitchButton.jsx`, visible to any authenticated trader or
admin). This calls `POST /settings/kill-switch` through order-engine's
Lambda, which writes an audit entry.

**CLI fallback** (use only if the UI/API is unreachable):

```bash
aws dynamodb put-item \
  --table-name stock-agent-dev-Settings \
  --item '{"settingKey": {"S": "KillSwitch"}, "value": {"BOOL": true}}' \
  --profile <profile> --region <region>
```

**Why this actually stops orders:** `risk_guard.check_kill_switch`
(inside `lambdas/order-engine/risk_guard.py`) is the FIRST check run on
every order submission, manual or auto-executed, and it is never
skipped regardless of config. It fails CLOSED - if the read itself
fails, the order is blocked anyway. Flipping this flag to `true` halts
every order path, including anything the auto-executor tries to submit.

**To resume trading:** repeat the same `put-item` with `"value":
{"BOOL": false}`, or use the same UI button (it toggles).

---

## 2. Force PAPER mode (stop LIVE routing without touching the kill switch)

**Fastest path — UI:** Admin logs in, opens `LiveModeSwitch.jsx`,
clicks "Switch to PAPER" (no typed confirmation required for the
PAPER direction - only switching TO LIVE requires that).

**CLI fallback:**

```bash
aws dynamodb put-item \
  --table-name stock-agent-dev-Settings \
  --item '{
    "settingKey": {"S": "TradingMode"},
    "value": {"S": "PAPER"},
    "updatedBy": {"S": "MANUAL-ROLLBACK"},
    "updatedAt": {"S": "'"$(date -u +%Y-%m-%dT%H:%M:%SZ)"'"}
  }' \
  --profile <profile> --region <region>
```

**Why this matters separately from the kill switch:** the kill switch
stops ALL orders outright. Forcing PAPER instead lets paper-simulated
orders keep flowing (useful for continuing to exercise the system
safely) while guaranteeing `lambdas/order-engine/handler.py`'s
`_resolve_trading_mode()` reads back `"PAPER"` and
`broker_adapter.get_adapter()` never routes to `AlpacaAdapter("LIVE")`
or a real-money ICICI order. Use this when you want to stop REAL money
movement specifically, without halting the whole system.

---

## 3. Disable auto-execution (stop unattended orders, leave manual trading open)

**Fastest path — UI:** Admin opens `AutoExecutionPanel.jsx`, unchecks
every symbol's AutoExecution toggle. Each uncheck calls `POST
/settings/auto-execution`, which writes an audit entry per change.

**CLI fallback** (repeat per symbol - there is no single
"disable-all" flag, by design, since each symbol's AutoExecution flag
is independent):

```bash
for symbol in AAPL RELIANCE VOD 7203 BHP ASML; do
  aws dynamodb put-item \
    --table-name stock-agent-dev-Settings \
    --item "{
      \"settingKey\": {\"S\": \"AutoExecution#${symbol}\"},
      \"enabled\": {\"BOOL\": false},
      \"default_quantity\": {\"N\": \"0\"}
    }" \
    --profile <profile> --region <region>
done
```

**Why manual trading still works after this:** `lambdas/auto-executor/handler.py`
is a SEPARATE Lambda from `order-engine` - it only decides WHETHER to
build and submit an auto-order; disabling its settings does not touch
`order-engine`'s own risk checks or the manual order-ticket flow at
all. A trader can still submit orders through the UI's Order Ticket
after this.

---

## 4. Release a stuck `UNKNOWN_PENDING_REVIEW` order and its lock

This is the most delicate procedure here - `UNKNOWN_PENDING_REVIEW` is
a DELIBERATELY sticky state (see `lambdas/order-engine/adapters/icici_adapter.py`):
it means a broker call either timed out or returned an ambiguous
response with no confirmed order ID, so the system does not know
whether the order actually reached the broker. The symbol+side
concurrent-duplicate lock (`_acquire_lock` /
`ICICI_LOCK#{userId}#{symbol}#{side}` row in `OrdersTable`) is
deliberately NEVER auto-released for this status - only a human can
clear it, after manually confirming the true state.

**Step 1 — confirm the real outcome at the broker BEFORE touching anything.**
Do not skip this. Check the broker's own order history/dashboard (Breeze
portal for ICICI, Alpaca dashboard for US) for an order matching this
symbol/side/approximate time. You are looking for one of three outcomes:

- **(a) The order was never placed at the broker.** Safe to clear and
  allow resubmission.
- **(b) The order WAS placed and filled/rejected/cancelled at the
  broker**, but the response never made it back to this system (e.g.
  a timeout after the broker had already processed it). Do NOT allow
  blind resubmission - manually reconcile the real fill into
  `OrdersTable` first (see Step 3), otherwise a resubmission could
  double the position.
- **(c) You genuinely cannot tell.** Treat as case (b) - the safer
  assumption when uncertain is "it might have gone through," not "it
  didn't."

**Step 2 — read the AuditLog entry for this order** to see the exact
reason it was marked `UNKNOWN_PENDING_REVIEW`:

```bash
aws dynamodb query \
  --table-name stock-agent-dev-AuditLog \
  --key-condition-expression "orderId = :oid" \
  --expression-attribute-values '{":oid": {"S": "<the orderId>"}}' \
  --profile <profile> --region <region>
```

**Step 3 — if the order WAS filled at the broker (case b above),**
manually write the correct terminal status into `OrdersTable` (NOT
`AuditLog` - AuditLog is append-only, never edit or delete rows there;
this write is to the OrdersTable row only):

```bash
aws dynamodb put-item \
  --table-name stock-agent-dev-Orders \
  --item '{
    "userId": {"S": "<the real userId>"},
    "orderId": {"S": "<the orderId>"},
    "symbol": {"S": "<symbol>"},
    "side": {"S": "<BUY or SELL>"},
    "status": {"S": "FILLED"},
    "brokerOrderId": {"S": "<the real broker order id you confirmed>"},
    "mode": {"S": "ICICI"},
    "timestamp": {"N": "<epoch millis>"}
  }' \
  --profile <profile> --region <region>
```

Then ALSO write a new AuditLog entry documenting the manual
reconciliation (never edit the original entry):

```bash
aws dynamodb put-item \
  --table-name stock-agent-dev-AuditLog \
  --item '{
    "orderId": {"S": "<the orderId>"},
    "timestamp": {"N": "'"$(date +%s%3N)"'"},
    "status": {"S": "MANUALLY_RECONCILED"},
    "userId": {"S": "MANUAL-ROLLBACK"},
    "mode": {"S": "ICICI"},
    "reason": {"S": "Manually confirmed FILLED at broker after UNKNOWN_PENDING_REVIEW; see broker portal confirmation."}
  }' \
  --profile <profile> --region <region>
```

**Step 4 — release the symbol+side lock** so a NEW order for this
symbol+side can be submitted (this does nothing to the
`UNKNOWN_PENDING_REVIEW` order's own row - it only clears the
separate lock row that is blocking future submissions):

```bash
aws dynamodb delete-item \
  --table-name stock-agent-dev-Orders \
  --key '{
    "userId": {"S": "<the userId>"},
    "orderId": {"S": "ICICI_LOCK#<userId>#<symbol>#<side>"}
  }' \
  --profile <profile> --region <region>
```

**Step 5 — if case (a) (order never reached the broker) — skip Step 3,
go straight to Step 4,** then resubmit the original order normally
through the UI/API if it's still wanted.

**⚠️ Never automate this sequence.** Every step above requires a human
to have actually looked at the broker's own records first. A script
that "auto-clears" `UNKNOWN_PENDING_REVIEW` without that human
confirmation step defeats the entire point of the status existing.

---

## Where these statuses/locks are enforced in code (for reference)

- Kill switch: `lambdas/order-engine/risk_guard.py::check_kill_switch`
- Trading mode resolution: `lambdas/order-engine/handler.py::_resolve_trading_mode`
- Auto-execution flags: `lambdas/auto-executor/handler.py` (reads `AutoExecution#{symbol}`)
- `UNKNOWN_PENDING_REVIEW` + lock: `lambdas/order-engine/adapters/icici_adapter.py`
  (`_acquire_lock`, `_release_lock`, `_write_unknown_pending`)
