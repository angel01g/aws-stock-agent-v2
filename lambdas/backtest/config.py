"""
PAPER TRADING ONLY. Not financial advice.
Trading involves risk of loss.

lambdas/backtest/config.py
------------------------------
Backtest simulation constants. All magic numbers here, per project
convention - handler.py never hardcodes a threshold inline.
"""

STARTING_CAPITAL = 100_000
POSITION_SIZE_PCT = 0.10  # 10% of capital per trade
COMMISSION_PCT = 0.001  # 0.1% per side (entry and exit each charged)
SLIPPAGE_PCT = 0.0005  # 0.05% per side
MAX_HOLD_CANDLES = 390  # ~1 trading day of 1-minute candles
STOP_LOSS_PCT = 0.02  # 2%
TAKE_PROFIT_PCT = 0.04  # 4%
MIN_TRADES_FOR_VALID = 30

ATHENA_POLL_INTERVAL_S = 2
ATHENA_MAX_POLLS = 30

MAX_DATE_RANGE_DAYS = 730  # 2 years

ALLOWED_SYMBOLS = ["AAPL", "RELIANCE", "VOD", "7203", "BHP", "ASML"]

# Thresholds that CAN be overridden per-request via the "overrides" body
# field (POST /backtest) - these are the defaults when no override is
# supplied. Mirrors lambdas/pattern-scanner/config.py / trading_core
# defaults so backtest results stay comparable to live scanning unless
# the user deliberately tunes them via ThresholdTuner.jsx.
RSI_OVERSOLD = 30
RSI_OVERBOUGHT = 70
VOLUME_SPIKE_MULTIPLIER = 2.0

# Names accepted in the "overrides" request body - anything else is
# rejected by handler.py rather than silently ignored.
ALLOWED_OVERRIDE_KEYS = [
    "RSI_OVERSOLD",
    "RSI_OVERBOUGHT",
    "VOLUME_SPIKE_MULTIPLIER",
    "STOP_LOSS_PCT",
    "TAKE_PROFIT_PCT",
    "POSITION_SIZE_PCT",
]
