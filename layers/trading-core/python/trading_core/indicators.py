"""
PAPER TRADING ONLY. Not financial advice.
Trading involves risk of loss.

layers/trading-core/python/trading_core/indicators.py
----------------------------------------------------------
Pure indicator math, extracted verbatim from
lambdas/pattern-scanner/handler.py (Layer 2) with NO logic changes -
only the import source changed. stdlib only, no numpy/pandas, to keep
the layer small.

All functions take a list of candle dicts (oldest -> newest), each
shaped {open, high, low, close, volume, timestamp} with plain float
values (see utils.candles_from_dynamo for normalising DynamoDB types
before calling into this module).
"""

RSI_PERIOD_DEFAULT = 14
MACD_FAST_PERIOD_DEFAULT = 12
MACD_SLOW_PERIOD_DEFAULT = 26
MACD_SIGNAL_PERIOD_DEFAULT = 9
BOLLINGER_PERIOD_DEFAULT = 20
BOLLINGER_STD_DEV_DEFAULT = 2.0


def _ema_series(values: list[float], period: int) -> list[float]:
    if not values:
        return []
    k = 2 / (period + 1)
    ema = [values[0]]
    for v in values[1:]:
        ema.append(v * k + ema[-1] * (1 - k))
    return ema


def calculate_rsi(candles: list[dict], period: int = RSI_PERIOD_DEFAULT) -> float | None:
    closes = [c["close"] for c in candles]
    if len(closes) < period + 1:
        return None
    gains, losses = [], []
    for i in range(1, len(closes)):
        delta = closes[i] - closes[i - 1]
        gains.append(max(delta, 0))
        losses.append(max(-delta, 0))
    avg_gain = sum(gains[-period:]) / period
    avg_loss = sum(losses[-period:]) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


def calculate_macd(
    candles: list[dict],
    fast_period: int = MACD_FAST_PERIOD_DEFAULT,
    slow_period: int = MACD_SLOW_PERIOD_DEFAULT,
    signal_period: int = MACD_SIGNAL_PERIOD_DEFAULT,
) -> dict | None:
    closes = [c["close"] for c in candles]
    if len(closes) < slow_period + signal_period:
        return None
    ema_fast = _ema_series(closes, fast_period)
    ema_slow = _ema_series(closes, slow_period)
    macd_line = [f - s for f, s in zip(ema_fast, ema_slow)]
    signal_line = _ema_series(macd_line, signal_period)
    histogram = macd_line[-1] - signal_line[-1]
    return {
        "macd": macd_line[-1],
        "signal": signal_line[-1],
        "histogram": histogram,
        "prev_macd": macd_line[-2] if len(macd_line) > 1 else macd_line[-1],
        "prev_signal": signal_line[-2] if len(signal_line) > 1 else signal_line[-1],
    }


def calculate_bollinger(
    candles: list[dict], period: int = BOLLINGER_PERIOD_DEFAULT, std_dev: float = BOLLINGER_STD_DEV_DEFAULT
) -> dict | None:
    closes = [c["close"] for c in candles]
    if len(closes) < period:
        return None
    window = closes[-period:]
    mean = sum(window) / period
    variance = sum((x - mean) ** 2 for x in window) / period
    stdev = variance ** 0.5
    return {
        "middle": mean,
        "upper": mean + std_dev * stdev,
        "lower": mean - std_dev * stdev,
        "std_dev": stdev,
    }


def calculate_ma(candles: list[dict], period: int) -> float | None:
    closes = [c["close"] for c in candles]
    if len(closes) < period:
        return None
    return sum(closes[-period:]) / period
