"""
PAPER TRADING ONLY. Not financial advice.
Signals are informational only.

lambdas/pattern-scanner/config.py
------------------------------------
All pattern-detection thresholds live here as named constants - never
hardcoded inline in handler.py - so they can be tuned without touching
detection logic.
"""

# --- Candlestick thresholds ---------------------------------------------
DOJI_BODY_THRESHOLD = 0.001          # body < 0.1% of price counts as a doji
HAMMER_LOWER_SHADOW_RATIO = 2.0      # lower shadow >= 2x body length
ENGULFING_BODY_RATIO = 1.0           # current body fully engulfs previous body

# --- Technical thresholds -------------------------------------------------
RSI_OVERSOLD = 30
RSI_OVERBOUGHT = 70
VOLUME_SPIKE_MULTIPLIER = 2.0        # volume > 2x the rolling average
MACD_SIGNAL_THRESHOLD = 0.0
BOLLINGER_STD_DEV = 2.0
SUPPORT_RESISTANCE_LOOKBACK = 20     # candles considered for S/R levels
MA_PERIODS = [20, 50, 200]

# --- RSI / MACD calculation periods ----------------------------------------
RSI_PERIOD = 14
MACD_FAST_PERIOD = 12
MACD_SLOW_PERIOD = 26
MACD_SIGNAL_PERIOD = 9
BOLLINGER_PERIOD = 20

# --- Scanner settings --------------------------------------------------
LOOKBACK_CANDLES = 50                # candles to fetch per symbol per run
MIN_CONFIDENCE_SCORE = 0.6           # patterns below this confidence are not written

# Symbols scanned each cycle - mirrors lambdas/fetcher/config.py SYMBOLS,
# using only the display_symbol/market_code pair (pattern-scanner reads
# from StockQuotes, which is already keyed by display symbol).
SYMBOLS = [
    ("AAPL", "NYSE"),
    ("RELIANCE", "NSE"),
    ("VOD", "LSE"),
    ("7203", "TSE"),
    ("BHP", "ASX"),
    ("ASML", "EURONEXT"),
]
