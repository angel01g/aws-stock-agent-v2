"""
PAPER TRADING ONLY. Not financial advice.
Signals are informational only.

lambdas/signal-engine/config.py
----------------------------------
Signal rules - each rule is a dict, easy to add/remove without touching
handler.py's evaluation logic. "indicator" conditions compare a numeric
indicator value against a named threshold (resolved below); "pattern"
conditions require that exact pattern_name to be present on the
triggering Patterns-table record (from the same scan batch - see
handler.py's _gather_context for how context patterns are assembled).
"""

RSI_OVERSOLD = 30
RSI_OVERBOUGHT = 70

SIGNAL_RULES = [
    {
        "name": "RSI_OVERSOLD_ENGULFING_BUY",
        "side": "BUY",
        "conditions": [
            {"indicator": "rsi", "op": "lt", "value": "RSI_OVERSOLD"},
            {"pattern": "BULLISH_ENGULFING"},
        ],
    },
    {
        "name": "RSI_OVERBOUGHT_ENGULFING_SELL",
        "side": "SELL",
        "conditions": [
            {"indicator": "rsi", "op": "gt", "value": "RSI_OVERBOUGHT"},
            {"pattern": "BEARISH_ENGULFING"},
        ],
    },
    {
        "name": "MACD_CROSSOVER_VOLUME_BUY",
        "side": "BUY",
        "conditions": [
            {"pattern": "MACD_BULLISH_CROSSOVER"},
            {"pattern": "VOLUME_SPIKE"},
        ],
    },
    {
        "name": "MACD_CROSSOVER_VOLUME_SELL",
        "side": "SELL",
        "conditions": [
            {"pattern": "MACD_BEARISH_CROSSOVER"},
            {"pattern": "VOLUME_SPIKE"},
        ],
    },
    {
        "name": "RESISTANCE_BREAK_BUY",
        "side": "BUY",
        "conditions": [{"pattern": "RESISTANCE_BREAKOUT"}],
    },
    {
        "name": "SUPPORT_BREAK_SELL",
        "side": "SELL",
        "conditions": [{"pattern": "SUPPORT_BREAKDOWN"}],
    },
    {
        "name": "MORNING_STAR_BUY",
        "side": "BUY",
        "conditions": [{"pattern": "MORNING_STAR"}],
    },
    {
        "name": "EVENING_STAR_SELL",
        "side": "SELL",
        "conditions": [{"pattern": "EVENING_STAR"}],
    },
]

# How far back (minutes) to look for *other* patterns on the same symbol
# when evaluating a multi-condition rule - e.g. RSI_OVERSOLD_ENGULFING_BUY
# needs both an RSI_OVERSOLD technical pattern AND a BULLISH_ENGULFING
# candlestick pattern; they may have been written in the same scan batch
# but as separate PatternsTable rows with the same timestamp, or a few
# rows apart if pattern-scanner iterates symbols sequentially.
CONTEXT_WINDOW_MINUTES = 2

BEDROCK_MODEL_ID = "anthropic.claude-3-haiku-20240307-v1:0"

BEDROCK_PROMPT_TEMPLATE = (
    "You are a trading signal analyst. A {pattern_name} pattern was "
    "detected on {symbol} at {timestamp}. RSI: {rsi}, MACD: {macd}, "
    "Volume ratio: {volume_ratio}, Price: {price}. Write a concise 1-2 "
    "sentence plain-English explanation of this signal and a confidence "
    "percentage. Do not give financial advice."
)

BEDROCK_MAX_TOKENS = 200
BEDROCK_TIMEOUT_FALLBACK_TEXT = "AI reasoning unavailable."
