#!/bin/bash
# =============================================================================
# PAPER TRADING ONLY until LIVE is explicitly enabled.
# Not financial advice. Trading involves risk of loss.
# =============================================================================
set -euo pipefail

# scripts/deploy.sh
# --------------------
# Usage: ./scripts/deploy.sh <aws-profile> <region>
# Example: ./scripts/deploy.sh default us-east-1
#
# ⚠️ CORRECTED AGAINST THE REAL REPO (updated again for the Layer 9
# compute-gap fix): the stack/file names below match
# what actually exists in infra/ and lambdas/ as of this layer - NOT
# the names in an earlier draft of this script, which referenced
# 06-auth.yaml, 07-orders.yaml, 08-order-iam.yaml, 11-token-refresh.yaml,
# and 12-live-mode.yaml. The real files are 07-auth.yaml, 08-orders.yaml,
# 09-order-iam.yaml, 13-live-mode.yaml - there is NO 11-token-refresh.yaml
# and NO icici-token-refresh Lambda, because Layer 7 made the ICICI
# session-token refresh a MANUAL out-of-band process (OrderEngineRole
# only gets GetSecretValue, never PutSecretValue - see
# infra/11-icici-secrets.yaml and docs/rollback.md). Referencing files
# that don't exist would make this script fail immediately on a real
# account - corrected rather than carried forward.
#
# THE SKIP WORKAROUND IS REMOVED. infra/15-compute.yaml (new) now
# provides the quotes-api/signals-api/pattern-scanner/backtest Lambda
# Function resources, and infra/09-order-iam.yaml now provides
# order-engine's - closing the gap that previously made 05-api.yaml
# and 13-live-mode.yaml undeployable. Both are now deployed for real,
# with their real function ARN/Name parameters supplied via
# `aws cloudformation describe-stacks` lookups below rather than
# placeholders.

PROFILE=${1:-default}
REGION=${2:-us-east-1}
STACK_PREFIX="stock-agent"

echo "Deploying to region: $REGION"
echo "Profile: $PROFILE"
echo ""
echo "⚠️  This script NEVER prints secret values. Secrets Manager secrets"
echo "⚠️  are created with inert placeholders by the relevant stacks below -"
echo "⚠️  populating REAL credentials is a separate, manual, out-of-band"
echo "⚠️  step documented in README.md. This script will not do it for you."
echo ""

# ── Tooling pre-flight ────────────────────────────────
command -v aws >/dev/null 2>&1 || { echo "ERROR: aws CLI not found on PATH." >&2; exit 1; }
if ! command -v cfn-lint >/dev/null 2>&1; then
  echo "ERROR: cfn-lint not found on PATH. Install with: pip install cfn-lint" >&2
  echo "        This script refuses to deploy without linting every template first." >&2
  exit 1
fi

# ── Helper: lint, then deploy, stop on first failure ──
deploy_stack() {
  local name=$1
  local template=$2
  shift 2

  echo "-- Linting $template --"
  if ! cfn-lint "$template"; then
    echo "ERROR: cfn-lint failed on $template. Stopping - no AWS changes made for this stack." >&2
    exit 1
  fi

  echo "-- Deploying $name --"
  if ! aws cloudformation deploy \
    --profile "$PROFILE" \
    --region "$REGION" \
    --template-file "$template" \
    --stack-name "${STACK_PREFIX}-${name}" \
    --capabilities CAPABILITY_NAMED_IAM CAPABILITY_AUTO_EXPAND \
    --no-fail-on-empty-changeset \
    "$@"; then
    echo "ERROR: deploy failed for $name ($template). Stopping - no further stacks will be deployed." >&2
    exit 1
  fi
  echo "   OK: $name deployed."
  echo ""
}

# ── Helper: resolve a CloudFormation export value by name ──
get_export() {
  local export_name=$1
  local value
  value=$(aws cloudformation list-exports \
    --profile "$PROFILE" --region "$REGION" \
    --query "Exports[?Name=='${export_name}'].Value" --output text)
  if [[ -z "$value" || "$value" == "None" ]]; then
    echo "ERROR: export ${export_name} not found. Was the stack that creates it deployed?" >&2
    exit 1
  fi
  echo "$value"
}

# ── MANDATORY DEPLOY ORDER (real file names) ──────────
# 01 must come before 02 (IAM needs table ARNs)
# 04 must come before 02 (IAM needs DLQ ARNs)
# 09 (order-iam) needs 08 (orders tables) + 10 (alpaca secrets) +
#   11 (icici secrets) + 12 (breeze layer, for order-engine's new
#   Function resource) ARNs - order-iam is deployed AFTER those,
#   not before, unlike the original draft's ordering.
# 16 (twelvedata secret) must deploy BEFORE 02 (iam-roles) - fetcher's
#   role has always required TwelveDataSecretArn as a parameter with
#   no Default, and until this fix no stack ever created that secret.
# 17 (compute-ingestion: fetcher/processor/signal-engine) needs 01
#   (StockPriceStreamArn/Name, StockQuotesTableName,
#   WsConnectionsTableName, PatternsTableName, SignalsTableName), 02
#   (the three roles), 04 (SignalAlertsTopicArn), and 16 (the secret) -
#   deployed after all of those.
# 03 (events) now ALSO needs SignalEngineFunctionName from 17 (in
#   addition to PatternScannerFunctionArn/Name from 15) - deployed
#   after both 15 and 17, not right after 02 as in earlier drafts.
# 15 (compute) needs 02 (PatternScannerRoleArn), 06 (BacktestRoleArn),
#   14 (trading-core layer) - deployed after all three.
# 05 (api) needs 07 (auth, for UserPoolArn), 09 (order-engine function),
#   15 (the other four functions), AND 13 (live-mode functions) -
#   deployed LAST among the API-shape stacks, not early, because it is
#   the one template that needs every other compute stack's real
#   output values as parameters.
# 13 (live-mode) needs 14 (trading-core layer) + 08 (orders table) +
#   09 (OrderEngineFunctionArn, for AutoExecutorRole's InvokeFunction
#   scoping and the settings/mode route) - deployed before 05, after 09.
# Do not change this order without re-checking every Fn::ImportValue
# in each template against what the preceding stacks actually export.

echo "═══════════════════════════════════════════"
echo "Checking if this deploy touches LIVE-capable infra..."
echo "═══════════════════════════════════════════"
echo "⚠️  infra/13-live-mode.yaml contains the LIVE mode switch Lambda and"
echo "⚠️  the auto-executor - both can eventually route REAL orders to REAL"
echo "⚠️  brokers once an admin flips TradingMode to LIVE in the app."
echo "⚠️  infra/05-api.yaml and infra/09-order-iam.yaml now also deploy"
echo "⚠️  order-engine itself - the Lambda that actually submits orders."
echo ""
read -r -p "Type 'I UNDERSTAND THIS DEPLOYS LIVE-CAPABLE INFRASTRUCTURE' to continue: " CONFIRMATION
if [[ "$CONFIRMATION" != "I UNDERSTAND THIS DEPLOYS LIVE-CAPABLE INFRASTRUCTURE" ]]; then
  echo "Confirmation text did not match exactly. Aborting - nothing was deployed." >&2
  exit 1
fi
echo ""

deploy_stack storage       infra/01-storage.yaml

# websocket-api only needs 01's WsConnectionsTable exports - deployed
# early, right after storage, so compute-ingestion (which needs its
# WebSocketManagementEndpoint output) and iam-roles (which can
# optionally take its WebSocketApiId to scope ProcessorLambdaRole's
# wildcard) can both reference it later in this same script.
deploy_stack websocket-api infra/18-websocket-api.yaml --parameter-overrides LambdaCodeBucket="${LAMBDA_CODE_BUCKET:?Set LAMBDA_CODE_BUCKET env var}"

deploy_stack sns-ses       infra/04-sns-ses.yaml --parameter-overrides AlertEmailAddress="${ALERT_EMAIL:?Set ALERT_EMAIL env var before running}"
deploy_stack twelvedata-secret infra/16-twelvedata-secret.yaml
deploy_stack iam-roles     infra/02-iam-roles.yaml --parameter-overrides \
  TwelveDataSecretArn="$(get_export "stock-agent-dev-TwelveDataSecretArn")" \
  WebSocketApiId="$(get_export "stock-agent-dev-WebSocketApiId")"
deploy_stack auth          infra/07-auth.yaml
deploy_stack orders        infra/08-orders.yaml
deploy_stack alpaca        infra/10-alpaca-secrets.yaml
deploy_stack icici         infra/11-icici-secrets.yaml
deploy_stack backtest      infra/06-backtest.yaml
deploy_stack trading-core-layer infra/14-trading-core-layer.yaml --parameter-overrides LambdaCodeBucket="${LAMBDA_CODE_BUCKET:?Set LAMBDA_CODE_BUCKET env var}"
deploy_stack breeze-layer  infra/12-breeze-layer.yaml --parameter-overrides LambdaCodeBucket="${LAMBDA_CODE_BUCKET}"

# order-iam now creates OrderEngineFunction itself - needs
# LambdaCodeBucket (for its Code.S3Key) and the breeze-layer export
# (already deployed above).
deploy_stack order-iam     infra/09-order-iam.yaml --parameter-overrides LambdaCodeBucket="${LAMBDA_CODE_BUCKET}"

# 15-compute creates quotes-api/signals-api/pattern-scanner/backtest -
# needs LambdaCodeBucket plus the TradingCoreLayerArn, PatternScannerRoleArn,
# and BacktestRoleArn exports (all already deployed above).
deploy_stack compute       infra/15-compute.yaml --parameter-overrides LambdaCodeBucket="${LAMBDA_CODE_BUCKET}"

# 17-compute-ingestion creates fetcher/processor/signal-engine - needs
# LambdaCodeBucket plus the role exports (from 02, already deployed),
# the stream/table/topic exports (from 01/04, already deployed), and
# now also 18's WebSocketManagementEndpoint so processor's broadcast
# is a real push, not a no-op.
deploy_stack compute-ingestion infra/17-compute-ingestion.yaml --parameter-overrides \
  LambdaCodeBucket="${LAMBDA_CODE_BUCKET}" \
  WebSocketManagementEndpoint="$(get_export "stock-agent-dev-WebSocketManagementEndpoint")"

# events now needs SignalEngineFunctionName (from 17, just deployed)
# in addition to PatternScannerFunctionArn/Name (from 15, already
# deployed) - moved here, after both compute stacks, rather than
# right after 02 as some earlier drafts assumed.
deploy_stack events infra/03-events.yaml --parameter-overrides \
  PatternScannerFunctionArn="$(get_export "stock-agent-dev-PatternScannerFunctionArn")" \
  PatternScannerFunctionName="$(get_export "stock-agent-dev-PatternScannerFunctionName")" \
  SignalEngineFunctionName="$(get_export "stock-agent-dev-SignalEngineFunctionName")" \
  FetcherFunctionArn="$(get_export "stock-agent-dev-FetcherFunctionArn")" \
  FetcherFunctionName="$(get_export "stock-agent-dev-FetcherFunctionName")"

# live-mode needs OrderEngineFunctionArn (from order-iam, just deployed).
ORDER_ENGINE_ARN=$(get_export "stock-agent-dev-OrderEngineFunctionArn")
deploy_stack live-mode     infra/13-live-mode.yaml --parameter-overrides \
  LambdaCodeBucket="${LAMBDA_CODE_BUCKET}" \
  OrderEngineFunctionArn="${ORDER_ENGINE_ARN}" \
  AlertEmailTopicArn="$(get_export "stock-agent-dev-SignalAlertsTopicArn")"

# api is deployed LAST among these because it needs every other
# compute stack's real outputs as parameters - resolved here via
# get_export rather than hand-typed, so a renamed export breaks loudly
# instead of silently deploying a broken integration.
deploy_stack api infra/05-api.yaml --parameter-overrides \
  UserPoolArn="$(get_export "stock-agent-dev-UserPoolArn")" \
  OrderEngineFunctionArn="${ORDER_ENGINE_ARN}" \
  OrderEngineFunctionName="$(get_export "stock-agent-dev-OrderEngineFunctionName")" \
  QuotesApiFunctionArn="$(get_export "stock-agent-dev-QuotesApiFunctionArn")" \
  QuotesApiFunctionName="$(get_export "stock-agent-dev-QuotesApiFunctionName")" \
  SignalsApiFunctionArn="$(get_export "stock-agent-dev-SignalsApiFunctionArn")" \
  SignalsApiFunctionName="$(get_export "stock-agent-dev-SignalsApiFunctionName")" \
  BacktestFunctionArn="$(get_export "stock-agent-dev-BacktestFunctionArn")" \
  BacktestFunctionName="$(get_export "stock-agent-dev-BacktestFunctionName")" \
  LiveModeFunctionArn="$(get_export "stock-agent-dev-LiveModeFunctionArn")" \
  SettingsAutoExecutionFunctionArn="$(get_export "stock-agent-dev-SettingsAutoExecutionFunctionArn")" \
  SettingsAutoExecutionFunctionName="$(get_export "stock-agent-dev-SettingsAutoExecutionFunctionName")"

# ── LAMBDA CODE DEPLOY (zip + update-function-code) ──
# Every function referenced below now has a real
# AWS::Lambda::Function resource (order-iam creates order-engine;
# 15-compute creates the other four; 13-live-mode already created
# live-mode/auto-executor/settings-auto-execution). The "skip on
# missing function" workaround is removed - a missing function here
# now means a real deploy problem, not a known, already-documented gap.
LAMBDAS=(
  fetcher
  processor
  ws-connect
  pattern-scanner
  signal-engine
  order-engine
  quotes-api
  signals-api
  backtest
  live-mode
  auto-executor
  settings-auto-execution
)

for fn in "${LAMBDAS[@]}"; do
  echo "-- Packaging Lambda: $fn --"
  (
    cd "lambdas/$fn"
    rm -rf package "${fn}.zip"
    if [[ -f requirements.txt ]]; then
      pip install -r requirements.txt -t package/ --quiet
    else
      mkdir -p package
    fi
    cp ./*.py package/ 2>/dev/null || true
    if [[ -d adapters ]]; then
      mkdir -p package/adapters
      cp adapters/*.py package/adapters/
    fi
    (cd package && zip -r "../${fn}.zip" . --quiet)
  )

  echo "-- Deploying code for: $fn --"
  if ! aws lambda update-function-code \
    --profile "$PROFILE" \
    --region "$REGION" \
    --function-name "stock-agent-${fn}" \
    --zip-file "fileb://lambdas/${fn}/${fn}.zip" \
    --no-cli-pager > /dev/null 2>&1; then
    echo "ERROR: update-function-code failed for stock-agent-${fn}. This function" >&2
    echo "       should exist by this point in the script - stopping rather than" >&2
    echo "       silently skipping, since the known missing-compute-resource gap" >&2
    echo "       this used to paper over has been closed." >&2
    exit 1
  fi
  echo "   OK: $fn code deployed."
  echo ""
done

# ── FRONTEND ──────────────────────────────────────────
echo "-- Building frontend --"
(
  cd frontend
  npm ci --silent
  npm run build

  FRONTEND_BUCKET=$(aws cloudformation list-exports \
    --profile "$PROFILE" --region "$REGION" \
    --query "Exports[?Name=='stock-agent-dev-FrontendHostingBucketName'].Value" \
    --output text)

  if [[ -z "$FRONTEND_BUCKET" || "$FRONTEND_BUCKET" == "None" ]]; then
    echo "ERROR: could not resolve FrontendHostingBucketName export. Is infra/01-storage.yaml deployed?" >&2
    exit 1
  fi

  aws s3 sync dist/ "s3://${FRONTEND_BUCKET}" --delete --profile "$PROFILE" --region "$REGION"
  echo "   OK: frontend synced to s3://${FRONTEND_BUCKET}"
  echo ""
  echo "⚠️  NOTE: there is no CloudFront distribution in this project yet"
  echo "⚠️  (Layer 9's original CloudFront+WAF scope was superseded by this"
  echo "⚠️  deploy/verify/seed-settings scope) - the frontend bucket is"
  echo "⚠️  reachable via its S3 static website endpoint only, unencrypted"
  echo "⚠️  by default. No 'aws cloudfront create-invalidation' step runs."
)

echo ""
echo "════════════════════════════════════════"
echo "Deploy complete."
echo "Run scripts/seed_settings.sh next (first deploy only)."
echo "Then run scripts/verify.sh to check health."
echo "════════════════════════════════════════"
