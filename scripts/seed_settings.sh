#!/bin/bash
# =============================================================================
# PAPER TRADING ONLY until LIVE is explicitly enabled.
# Not financial advice. Trading involves risk of loss.
# =============================================================================
set -euo pipefail

# scripts/seed_settings.sh
# ----------------------------
# Seeds required SettingsTable items on first deploy. Safe to re-run
# (idempotent PutItem - re-running will NOT reset a value an admin has
# since changed, e.g. TradingMode or an AutoExecution flag, back to
# these defaults, because put-item here always writes the SAME
# default values - re-running this after go-live would be a real
# footgun. See the confirmation prompt below.)
#
# ⚠️ CORRECTED AGAINST THE REAL REPO:
#   - Table name uses the real ${ProjectName}-${Stage}-Settings pattern,
#     not a bare "SettingsTable".
#   - Added "IciciOrdersEnabled" = false (Layer 7's fail-closed gate for
#     routing orders to the real ICICI adapter) - not in the original
#     spec, but required: adapters/icici_adapter.py refuses to place
#     any order unless this is explicitly true in SettingsTable.
#   - "BrokerPaperEnabled" is real (Layer 6/7's get_adapter() routing
#     flag) - kept as specified.

PROFILE=${1:-default}
REGION=${2:-us-east-1}
STAGE=${STAGE:-dev}
PREFIX="stock-agent-${STAGE}"
TABLE="${PREFIX}-Settings"

echo "⚠️  This will overwrite KillSwitch, TradingMode, BrokerPaperEnabled,"
echo "⚠️  IciciOrdersEnabled, and every AutoExecution#{symbol} flag in"
echo "⚠️  ${TABLE} back to their FIRST-DEPLOY defaults (all OFF / PAPER)."
echo "⚠️  Re-running this against a LIVE or already-configured environment"
echo "⚠️  will silently discard any settings an admin has since changed."
echo ""
read -r -p "Type 'SEED' to proceed: " CONFIRM
if [[ "$CONFIRM" != "SEED" ]]; then
  echo "Aborted - no changes made."
  exit 1
fi

echo "Seeding ${TABLE}..."

aws dynamodb put-item \
  --profile "$PROFILE" --region "$REGION" \
  --table-name "$TABLE" \
  --item '{
    "settingKey": {"S": "KillSwitch"},
    "value":      {"BOOL": false}
  }'

aws dynamodb put-item \
  --profile "$PROFILE" --region "$REGION" \
  --table-name "$TABLE" \
  --item '{
    "settingKey": {"S": "TradingMode"},
    "value":      {"S": "PAPER"}
  }'

aws dynamodb put-item \
  --profile "$PROFILE" --region "$REGION" \
  --table-name "$TABLE" \
  --item '{
    "settingKey": {"S": "BrokerPaperEnabled"},
    "value":      {"BOOL": false}
  }'

# Layer 7 fail-closed gate - adapters/icici_adapter.py refuses to place
# any order (even a PAPER-routed one) unless this is explicitly true.
aws dynamodb put-item \
  --profile "$PROFILE" --region "$REGION" \
  --table-name "$TABLE" \
  --item '{
    "settingKey": {"S": "IciciOrdersEnabled"},
    "value":      {"BOOL": false}
  }'

for symbol in AAPL RELIANCE VOD 7203 BHP ASML; do
  aws dynamodb put-item \
    --profile "$PROFILE" --region "$REGION" \
    --table-name "$TABLE" \
    --item "{
      \"settingKey\": {\"S\": \"AutoExecution#${symbol}\"},
      \"enabled\":  {\"BOOL\": false},
      \"default_quantity\": {\"N\": \"0\"}
    }"
done

echo "${TABLE} seeded."
echo ""
echo "All flags are OFF/PAPER. Nothing in this script enables LIVE mode,"
echo "auto-execution, or real broker order routing - every one of those"
echo "requires a separate, explicit, authenticated admin action in the app."
