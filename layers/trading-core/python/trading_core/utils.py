"""
PAPER TRADING ONLY. Not financial advice.
Trading involves risk of loss.

layers/trading-core/python/trading_core/utils.py
-------------------------------------------------------
Small shared helpers used by both the live pattern-scanner and the
backtest replay engine.
"""


def candles_from_dynamo(items: list[dict]) -> list[dict]:
    """Normalise a list of DynamoDB items (Decimal/str typed attributes)
    into plain-float candle dicts: {open, high, low, close, volume,
    timestamp}. Assumes items are already in the desired order (this
    function does not sort)."""
    candles = []
    for it in items:
        candles.append(
            {
                "open": float(it["open"]),
                "high": float(it["high"]),
                "low": float(it["low"]),
                "close": float(it["close"]),
                "volume": float(it.get("volume", 0)),
                "timestamp": it["timestamp"],
            }
        )
    return candles


def validate_symbol(symbol: str, allowed: list[str]) -> bool:
    """True if symbol is a non-empty string present in allowed."""
    if not symbol or not isinstance(symbol, str):
        return False
    return symbol in allowed
