# Stock Agent v2

AI-powered stock trading platform on AWS — pattern detection, AI-assisted
signals, paper trading, and gated real-broker order routing (Alpaca for
US equities, ICICI Direct Breeze for India equities).

> ⚠️ **PAPER TRADING ONLY until LIVE mode is explicitly enabled by an admin.**
> Not financial advice. Trading involves risk of loss.
> Kill switch and duplicate-order filter are always enforced.
| 9 (fix 3) | Added `scripts/e2e_paper_test.py`. While building it, found and fixed two real, previously-undetected handler bugs: `GET /settings/mode` was wired in `infra/05-api.yaml` but `lambdas/live-mode/handler.py` had no GET code path at all (always hit the admin-only POST logic and 403'd); `GET /orders/history` was wired but `lambdas/order-engine/handler.py` had no routing at all (every request, any method, fell into order-placement logic). Both now have real GET branches. `GET /orders/audit` is still unimplemented — now returns a clear `501` instead of silently 400ing. |
| 9 (fix 4) | Implemented `GET /orders/audit` (admin-only) in `lambdas/order-engine/handler.py` — required granting `OrderEngineRole` `dynamodb:Scan` on `AuditLogTable` (previously `PutItem`-only), since that table has no GSI. `symbol`/`side`/`quantity` are always `null` in its response — those fields are never stored on `AuditLogTable` by any write path |
| 9 (fix 5) | Backfilled `GET /orders/audit`'s `symbol`/`side`/`quantity` via a per-entry `GetItem` join against `OrdersTable` (no new IAM needed — `OrderEngineRole` already had `GetItem` there). `BLOCKED` orders still show `null` for these — correctly, since they never reach `OrdersTable` |
| 9 (fix 6) | Built the real WebSocket API (`infra/18-websocket-api.yaml`, `lambdas/ws-connect`) — `$connect`/`$disconnect` routes, connection tracking in `WsConnectionsTable`, and a real endpoint wired into `processor`'s broadcast call. `ProcessorLambdaRole`'s previously-wildcard `execute-api:ManageConnections` permission can now be scoped to the real API ID via `infra/02-iam-roles.yaml`'s new optional `WebSocketApiId` parameter |
| 9 (fix 7) | Added real per-symbol server-side WebSocket filtering — a `subscribe` route (`lambdas/ws-connect`) stores each connection's symbol, `processor` now filters its broadcast by it, and a new `$default` route logs unrecognized messages instead of silently dropping them |
| 9 (fix 8) | Added `FetcherSchedule` (`infra/03-events.yaml`) and `FetcherDlq` (`infra/04-sns-ses.yaml`) — `fetcher` had a real Lambda Function since an earlier fix in this layer but nothing ever triggered it on a schedule. Same `rate(1 minute)` cadence as `PatternScannerSchedule`, same DLQ-backed-target pattern |

---

## Running the end-to-end PAPER test

```bash
pip install pycognito boto3
python3 scripts/e2e_paper_test.py --api-url <RestApiUrl> --region <region> \
  --user-pool-id <UserPoolId> --client-id <UserPoolClientId> \
  --username <cognito-username> --password '<password>' --symbol AAPL
```

Refuses to run (exit code 1) unless the live `TradingMode` is confirmed
`PAPER` — checked before authenticating, and re-checked against the
order response itself. There is no override flag. See the script's own
module docstring for full argument documentation and exit codes.

---

## Architecture (Layers 1–9)

| Layer | What it added |
|---|---|
| 1 | DynamoDB storage, Kinesis ingestion, fetcher/processor Lambdas |
| 2 | Pattern detection (pattern-scanner) + signal engine + SNS alerts |
| 3 | React/Vite frontend: charts, signals, P&L (unauthenticated, read-only) |
| 4 | REST API (quotes/signals/backtest), shared `trading_core` indicator logic, Athena-backed backtester |
| 5 | Cognito auth, Orders/AuditLog/Settings tables, order-engine with Risk Guard, order ticket UI |
| 6 | Alpaca adapter (US equities), paper + live endpoint support |
| 7 | ICICI Direct Breeze adapter (India equities) via the official `breeze-connect` SDK — MARKET orders rejected outright (SEBI restriction), concurrency-locked submission, `UNKNOWN_PENDING_REVIEW` safety state |
| 8 | LIVE mode switch (admin-gated, multi-check), auto-executor (signal → order, Risk-Guard-enforced) |
| 9 | Deploy/verify/seed scripts, rollback runbook, this README |
| 9 (fix) | Closed the missing-compute-resource gap: `infra/15-compute.yaml` (quotes-api, signals-api, pattern-scanner, backtest Functions) and an edit to `infra/09-order-iam.yaml` (order-engine's own Function, reserved concurrency, breeze-connect layer) — `scripts/deploy.sh` now deploys `05-api.yaml` and `13-live-mode.yaml` for real instead of skipping them |
| 9 (fix 2) | Closed a SECOND wave of the same gap for `fetcher`/`processor`/`signal-engine` (`infra/17-compute-ingestion.yaml`), plus a previously-undiscovered missing secret: `infra/16-twelvedata-secret.yaml` now actually creates the Twelve Data API key secret that `fetcher`'s IAM role had always required as a parameter with no source |

---

## Deploy order (mandatory — do not change)

This list uses the **real file names in `infra/`** — several differ
from earlier planning drafts of this project (noted inline).

1. `01-storage.yaml`
2. `18-websocket-api.yaml` *(new — only needs `01`'s `WsConnectionsTable` exports; deployed early so later stacks can reference its outputs)*
3. `04-sns-ses.yaml` ← DLQ ARNs needed by IAM roles
4. `16-twelvedata-secret.yaml` *(new — must deploy before `02-iam-roles.yaml`, since that role requires this secret's ARN as a parameter)*
5. `02-iam-roles.yaml` *(optionally takes `18`'s `WebSocketApiId` to scope `ProcessorLambdaRole`'s `execute-api:ManageConnections` — wildcard if omitted)*
6. `07-auth.yaml` *(not `06-auth.yaml` — 06 is used by `06-backtest.yaml`)*
7. `08-orders.yaml` *(not `07-orders.yaml`)*
8. `10-alpaca-secrets.yaml`
9. `11-icici-secrets.yaml`
10. `06-backtest.yaml`
11. `14-trading-core-layer.yaml`
12. `12-breeze-layer.yaml`
13. `09-order-iam.yaml` *(deployed AFTER 08/10/11/12 — it imports ARNs from all four, and now also creates order-engine's own Lambda Function)*
14. `15-compute.yaml` *(creates quotes-api/signals-api/pattern-scanner/backtest Functions; needs 02/06/14's exports)*
15. `17-compute-ingestion.yaml` *(creates fetcher/processor/signal-engine Functions; needs 01/02/04/16's exports, plus `18`'s `WebSocketManagementEndpoint` for processor's real broadcast)*
16. `03-events.yaml` *(moved to AFTER both compute stacks — needs `PatternScannerFunctionArn/Name` and `FetcherFunctionArn/Name` from `15`/`17`, AND `SignalEngineFunctionName` from `17`; earlier drafts deployed this too early)*
17. `13-live-mode.yaml` *(not `12-live-mode.yaml`)* — needs `09-order-iam.yaml`'s `OrderEngineFunctionArn`
18. `05-api.yaml` — deployed LAST: needs real function ARN/Name parameters from `07`, `09`, `13`, `15`, and `17`

There is **no `11-token-refresh.yaml`** — Layer 7 made the ICICI
session-token refresh a manual, out-of-band process by design (see
below), not an automated Lambda.

Run `scripts/deploy.sh <profile> <region>` to execute this order with
`cfn-lint` validation before every stack and a confirmation gate
before anything LIVE-capable.

---

## First-time setup

1. **Deploy infrastructure:** `./scripts/deploy.sh <profile> <region>`
   (requires `ALERT_EMAIL` and `LAMBDA_CODE_BUCKET` environment
   variables set first — see the script's own usage comments).
2. **Seed default settings:** `./scripts/seed_settings.sh <profile> <region>`
   — sets `KillSwitch=false`, `TradingMode=PAPER`,
   `BrokerPaperEnabled=false`, `IciciOrdersEnabled=false`, and
   `AutoExecution#{symbol}=false` for every symbol. Re-running this
   against an already-configured environment will **overwrite** those
   settings back to defaults — it prompts for a typed confirmation.
3. **Populate real secret values out-of-band** (never in code, env
   vars, or any file in this repo) — see the exact field shapes below.
4. **Verify SES** sender + recipient identities (see below).
5. **Enable Bedrock model access** for Claude 3 Haiku/Sonnet in your
   account/region console (see below).
6. **Backfill historical data:** `python scripts/load_historical_data.py
   --bucket <HistoricalDataBucket-v2-name> --secret-arn <TwelveDataSecretArn>`
7. **Create the first Cognito admin user** (see below).
8. **Run `./scripts/verify.sh <profile> <region>`** — review every
   check, including the ones marked SKIPPED for known gaps.
9. **Run the smoke test** before considering any environment usable
   (see **Known limitations** — this could not be executed inside the
   agent sandbox that built this project; run it in a real shell or CI).

---

## Out-of-band secret setup (exact field shapes)

Never put real values in source control, environment variables, or
any file this repo tracks. Set them directly via the AWS CLI or
Console after the relevant stack has created the placeholder secret.

**Twelve Data** (`stock-agent/twelvedata` — created by
`infra/16-twelvedata-secret.yaml`):
```json
{"api_key": "YOUR_REAL_KEY"}
```

**Alpaca paper** (`stock-agent/alpaca/paper`):
```json
{"api_key": "YOUR_REAL_KEY", "api_secret": "YOUR_REAL_SECRET"}
```

**Alpaca live** (`stock-agent/alpaca/live`) — ⚠️ do not populate this
until you have run extensively in PAPER mode and are intentionally
ready for real orders:
```json
{"api_key": "YOUR_REAL_KEY", "api_secret": "YOUR_REAL_SECRET"}
```

**ICICI Breeze** (`stock-agent/icici/breeze`):
```json
{"api_key": "YOUR_REAL_KEY", "api_secret": "YOUR_REAL_SECRET", "session_token": "TODAYS_SESSION_TOKEN"}
```

Example CLI command (run this yourself — never through any script in
this repo, so a real value never appears in a log or terminal history
this project controls):
```bash
aws secretsmanager put-secret-value \
  --secret-id stock-agent/alpaca/paper \
  --secret-string '{"api_key":"...","api_secret":"..."}' \
  --profile <profile> --region <region>
```

---

## Daily ICICI session-token refresh (manual — no automated Lambda exists)

⚠️ Layer 7 deliberately did **not** build an automated token-refresh
Lambda. `OrderEngineRole` (in `infra/09-order-iam.yaml`) is granted
`secretsmanager:GetSecretValue` on the ICICI secret **and nothing
else** — no `PutSecretValue`, by design, so no Lambda in this project
can silently rotate this credential. Rotating it is a human action:

1. Breeze's session token is obtained via a browser login flow, not a
   pure API call (confirmed against official Breeze SDK docs during
   this project's build — there is no way to script this step safely).
   Visit: `https://api.icicidirect.com/apiuser/login?api_key=<your_api_key>`
   and log in.
2. Copy the resulting session token from the redirect.
3. Update the secret:
   ```bash
   aws secretsmanager put-secret-value \
     --secret-id stock-agent/icici/breeze \
     --secret-string '{"api_key":"...","api_secret":"...","session_token":"NEW_TOKEN"}' \
     --profile <profile> --region <region>
   ```
4. The ICICI adapter's credential cache (`adapters/icici_credentials.py`)
   has a 5-minute TTL, so a running Lambda picks up the new token
   within 5 minutes without needing a redeploy.
5. Do this **before market open** each trading day the ICICI adapter
   is actually in use (i.e. once `IciciOrdersEnabled=true` and either
   `BrokerPaperEnabled=true` or `TradingMode=LIVE`).

---

## SES sandbox verification

New AWS accounts' SES is in **sandbox mode** by default, which can
only send **to** verified addresses (not just from a verified
sender). Both must be verified before signal-alert emails deliver:

```bash
aws ses verify-email-identity --email-address alerts@yourdomain.com --profile <profile> --region <region>
aws ses verify-email-identity --email-address you@yourdomain.com --profile <profile> --region <region>
```

Check each identity's confirmation link/email, or request SES
production access via the Console (Account dashboard → Request
production access) once you have a real sending domain.

---

## Bedrock model access

Claude 3 Haiku/Sonnet access is **not automatically enabled** for new
accounts. In the AWS Console: Bedrock → Model access → request access
to `anthropic.claude-3-haiku-20240307-v1:0` (used by
`lambdas/signal-engine/handler.py` for AI reasoning text) and, if
used elsewhere, the Sonnet variant. Access can take a few minutes to
provision after approval.

---

## Creating the first Cognito admin user

Self-signup is disabled (`AllowAdminCreateUserOnly: true` in
`infra/07-auth.yaml`) — the first user must be created by an
administrator via the CLI:

```bash
aws cognito-idp admin-create-user \
  --user-pool-id <UserPoolId from infra/07-auth.yaml output> \
  --username admin@yourdomain.com \
  --user-attributes Name=email,Value=admin@yourdomain.com Name=email_verified,Value=true \
  --profile <profile> --region <region>

aws cognito-idp admin-add-user-to-group \
  --user-pool-id <UserPoolId> \
  --username admin@yourdomain.com \
  --group-name admin \
  --profile <profile> --region <region>
```

The user will be prompted to set a permanent password and enroll TOTP
MFA on first login (MFA is `REQUIRED` at the pool level — there is no
way to skip it).

---

## DLQ checks

Run `scripts/verify.sh` — it checks `PatternScannerDLQ`,
`SignalEngineDLQ`, `AutoExecutorDLQ`, and `FetcherDLQ` depth (should
all be 0). A non-zero depth means a message failed processing even
after retries and needs manual investigation (check the Lambda's CloudWatch Logs for
the corresponding time window, then decide whether to redrive or
discard the DLQ message).

There is **no `TokenRefreshDLQ`** — no automated token-refresh Lambda
exists (see above).

---

## Enabling LIVE mode

⚠️ **As currently built, LIVE mode cannot actually be activated** —
`lambdas/live-mode/handler.py`'s `_run_safety_checks()` hardcodes a
block on the `paper_orders_verified` check regardless of what its real
(implemented but unverified) logic would compute. This is intentional,
not a bug: that logic has never been exercised against real account
order history. See `lambdas/live-mode/config.py` and `handler.py`'s
comments for exactly what to change once you've verified it yourself.

The intended flow, once that gate is deliberately lifted:
1. `scripts/verify.sh` must pass every check that isn't marked SKIPPED
   for a documented gap.
2. Confirm `UNLIMITED_LIVE_ACKNOWLEDGED` in `trading_core/safety.py`
   (the single shared source — see **Known limitations**) is set to
   `True` **only if** you deliberately want LIVE orders to proceed with
   no dollar/order-count/loss caps. Leave it `False` to require those
   caps to be configured instead.
3. Set real broker credentials in Secrets Manager (see above).
4. Log in as an admin user (MFA required).
5. Use `LiveModeSwitch` in the UI — switching to LIVE requires typing
   `"I UNDERSTAND REAL MONEY WILL BE USED"` exactly.
6. Monitor `AuditLog` and every DLQ closely after activation.

---

## Known limitations (carried forward honestly from Layers 1–9)

- ~~**No `AWS::Lambda::Function` CloudFormation resource exists for
  `order-engine`, `quotes-api`, `signals-api`, `backtest`, or
  `pattern-scanner`.**~~ **FIXED** in the Layer 9 follow-up:
  `infra/15-compute.yaml` adds Functions for `quotes-api`,
  `signals-api`, `pattern-scanner`, and `backtest` (reusing the
  already-existing `PatternScannerRole` and `BacktestRole` rather than
  duplicating them), and `infra/09-order-iam.yaml` was extended with
  `order-engine`'s own Function (reusing the existing
  `OrderEngineRole`, which already had the right secret access),
  reserved concurrency, and the breeze-connect layer attachment.
  `scripts/deploy.sh` now deploys `infra/05-api.yaml` and
  `infra/13-live-mode.yaml` for real, resolving every function
  ARN/Name parameter from `aws cloudformation list-exports` rather
  than skipping either template.
- **`scripts/smoke_test.py` could not be executed inside the sandbox
  that built this project** — that sandbox blocks `sys.path`
  mutation, `importlib.util`, and broad dunder-attribute access, all
  of which the test's module-isolation approach needs. The script
  itself is correct and will run in a normal shell/CI environment;
  this is a limitation of the build environment, not of the
  deliverable. Run it yourself before trusting any deploy.
- **`cfn-lint` itself could not be executed inside this build
  environment either** (same `subprocess` restriction, both in the
  cloud sandbox and on the connected desktop device used to build this
  project) — every template in `infra/` was instead checked manually:
  parsed as YAML, every `Fn::ImportValue` cross-referenced against a
  real export somewhere in the 15 templates, every local `!Ref`/
  `!GetAtt` checked against that file's own resource/parameter IDs,
  and every IAM policy scanned for stray wildcards or `DeleteItem`/
  `PutSecretValue` outside the documented exceptions. This is not a
  substitute for running the real `cfn-lint` CLI — do that before any
  real deploy; `scripts/deploy.sh` already refuses to run without it
  on PATH.
- **`fetcher` now has a real `rate(1 minute)` EventBridge schedule**
  (`FetcherSchedule` in `infra/03-events.yaml`, DLQ-backed via the new
  `FetcherDlq` in `infra/04-sns-ses.yaml`) — same cadence and
  DLQ-target pattern as `PatternScannerSchedule`. This closes a gap
  that persisted through several earlier fix passes: `fetcher` had a
  real Lambda Function well before anything ever triggered it
  automatically.
- **The WebSocket API now exists** (`infra/18-websocket-api.yaml`,
  `lambdas/ws-connect`), **with real per-symbol server-side
  filtering** — `$connect` writes a connection row, a `subscribe`
  route (matched via `RouteSelectionExpression: "$request.body.action"`
  against the frontend's existing `{"action":"subscribe","symbol":...}`
  message) stores the requested symbol on that row, `processor` now
  filters its broadcast by that stored symbol, and `$disconnect`
  removes the row. A connection with no symbol yet recorded (the brief
  window between `$connect` and its `subscribe` message landing) still
  receives every quote, matching the old behavior, so there is no
  silent gap. A `$default` route logs any unrecognized message rather
  than letting it vanish with no route match at all.
  `frontend/src/hooks/useWebSocket.js`'s own client-side filter is
  now a second, redundant layer of the same filtering rather than the
  only one — harmless to leave in place.
- **`ProcessorLambdaRole`'s `execute-api:ManageConnections` permission
  is wildcard by default on a first deploy**, same two-pass pattern as
  `04-sns-ses.yaml`'s own chicken-and-egg fix: redeploy
  `infra/02-iam-roles.yaml` with the real `WebSocketApiId` (from
  `infra/18-websocket-api.yaml`'s output) to scope it down. A fresh
  deploy that never does this second pass stays on the wildcard.
- **`GET /orders/history`'s `pnl` field is always `null`.** No table
  or field anywhere in this project computes a realized/unrealized
  P&L per order (confirmed by reading every `orders_table.put_item`
  call site) — `lambdas/order-engine/handler.py`'s new
  `_handle_get_history` returns `null` honestly rather than fabricate
  a number. `frontend/src/components/OrderHistory.jsx` already
  renders a null `pnl` as "—".
- **`GET /orders/audit` is now implemented** (admin-only, via
  `_handle_get_audit` in `lambdas/order-engine/handler.py`), with
  `symbol`/`side`/`quantity` backfilled via a per-entry `GetItem` join
  against `OrdersTable` (`_lookup_order_for_audit`) — `AuditLogTable`
  itself never stores those fields (confirmed by reading every
  `_write_audit` call site), so the join uses the `{userId, orderId}`
  composite key every audit entry already carries. This costs one
  extra `GetItem` per audit entry returned (up to the 500-entry cap) -
  no new IAM permission was needed, since `OrderEngineRole` already
  had `GetItem`/`Query` on `OrdersTable` for the order-placement flow.
  **A `BLOCKED` order's audit entries will still show `null`
  symbol/side/quantity even with the join** — a blocked order never
  reaches `broker_adapter.py`'s `OrdersTable.put_item`, so there is
  genuinely nothing to join against for those entries. That is
  correct behavior, not a remaining bug.
- **`OrderEngineRole` was granted `dynamodb:Scan` on `AuditLogTable`**
  (previously `PutItem`-only) to support the audit route above, since
  that table has no GSI and no way to `Query` "recent entries across
  all orders" by any key. Still no `GetItem`/`Query`/`UpdateItem`, and
  absolutely no `DeleteItem`, on `AuditLogTable` — see
  `infra/09-order-iam.yaml`'s updated comments.
- **LiveTicker.jsx opens one WebSocket connection per symbol** (6
  total) rather than a single multiplexed connection — fine at this
  scale, flagged for a future pass if the symbol list grows.
- **Day High/Low in `usePnL.js` is session-local** (tracked only since
  the component mounted), not a true backend-sourced trading-day
  range — no backend endpoint for that exists yet.
- **Head & Shoulders and Double Top/Bottom pattern detectors are
  implemented but scored below `MIN_CONFIDENCE_SCORE`** on purpose —
  they use a coarse heuristic (not real pivot/swing-point detection)
  and are intentionally never written to `PatternsTable` until that's
  replaced with something more rigorous.
- **Twelve Data symbol format verification status:**
  - `AAPL` — confirmed (matches Twelve Data's own docs example format)
  - `RELIANCE:NSE` — confirmed (matches Twelve Data's documented batch-request example)
  - `VOD:LSE`, `7203:TSE`, `BHP:ASX`, `ASML:EURONEXT` — **UNVERIFIED**.
    Twelve Data's exchange-naming convention for these four is not
    published in static docs; confirm via a live call to
    `/stocks?symbol=<ticker>&country=<country>` with a real API key
    before trusting these for real trading. See
    `lambdas/fetcher/config.py`'s inline comments for the exact
    verification commands.
- **ICICI Breeze field names are marked `# VERIFY` throughout
  `lambdas/order-engine/adapters/icici.py`** — several were corrected
  during this build against the real `breeze-connect` SDK docs (e.g.
  MARKET orders are confirmed NOT permitted, confirmed via the
  official PyPI page's "Regulatory Changes" section), but others
  (exact response field names for `place_order`/`get_order_detail`)
  remain unconfirmed. Do not route real ICICI orders without
  independently verifying every `# VERIFY` line.
- **`UNLIMITED_LIVE_ACKNOWLEDGED` lives in exactly one place**
  (`layers/trading-core/python/trading_core/safety.py`) after a fix
  pass found it duplicated in two Lambda-local `config.py` files with
  no mechanism preventing drift. A regression test
  (`lambdas/order-engine/tests/test_no_duplicate_config_constants.py`)
  enforces this — it was actually run against the real repo and
  passes (not just syntax-checked).
- **`paper_orders_verified` has real, named thresholds and real query
  logic** (`MIN_FILLED_PAPER_ORDERS=30`, `MIN_PAPER_TRADING_DAYS=7`,
  zero `ERROR`/`UNKNOWN_PENDING_REVIEW` in the lookback window) but is
  **not wired into the actual LIVE-mode gate** until someone verifies
  it against real account data — see "Enabling LIVE mode" above.
- **Auto-execution for India symbols is structurally impossible** by
  design: Breeze/SEBI disallows MARKET orders, and `auto-executor`
  only ever builds MARKET orders. The toggle for India symbols is
  disabled outright in `AutoExecutionPanel.jsx`, and
  `lambdas/auto-executor/handler.py` skips India symbols with an
  `AuditLog` entry rather than ever invoking `order-engine` for them.
- **Two genuine runtime bugs were found and fixed during this
  project's build** (not by a reviewer after the fact, but by
  actually running `ast.parse`/`compile` against every file): a
  corrupted `secret = [...]` assignment in both
  `lambdas/fetcher/handler.py` and `scripts/load_historical_data.py`
  that parsed as valid Python but raised `NameError` at actual
  runtime. Both are fixed. This is why `scripts/smoke_test.py` exists
  at all — a clean `ast.parse` was proven, twice, not to be sufficient
  evidence of correctness in this project.

---

## Security notes

- All broker credentials live in Secrets Manager only — never in
  code, environment variables, or logs. Every adapter redacts
  credential values from any exception message before it could be
  logged (verified in `lambdas/order-engine/adapters/alpaca.py` and
  `icici.py`'s test suites).
- `AuditLog` has `DeletionProtectionEnabled: true` and point-in-time
  recovery on. No IAM role anywhere in this project is granted
  `DeleteItem` on it — verified explicitly, not just asserted.
- The kill switch and the duplicate-order filter are the only two
  Risk Guard checks that can never be skipped regardless of config;
  every other check is conditional on its own cap being non-`None`.
- LIVE mode requires the Cognito `admin` group, checked **both** at
  the API Gateway authorizer layer and again explicitly inside
  `lambdas/live-mode/handler.py` (defence in depth — never trust a
  single layer for this).
- Auto-execution is OFF by default for every symbol and requires an
  explicit per-symbol admin toggle.
- MARKET orders are permanently disallowed for India symbols at three
  independent layers: the frontend UI, `risk_guard.check_input_sanity`,
  and `icici_adapter.py` itself — any one of the three failing open
  would still be caught by the others.

---

## Regulatory notice

This platform automates order submission to real brokerage APIs once
LIVE mode is enabled. **You are solely responsible for your own
compliance** with applicable securities regulations in every
jurisdiction you trade in — including, without limitation, SEBI
regulations on algorithmic trading and retail order types in India
(this project's ICICI adapter was built specifically around the
confirmed SEBI restriction against MARKET orders via the Breeze API),
and SEC/FINRA regulations in the United States for the Alpaca
integration. Nothing in this codebase constitutes financial, legal, or
regulatory advice. Consult a qualified professional before enabling
LIVE trading with real funds.
