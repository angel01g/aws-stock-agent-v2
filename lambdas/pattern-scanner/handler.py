"""
PAPER TRADING ONLY. Not financial advice.
Signals are informational only.

lambdas/pattern-scanner/handler.py
--------------------------------------
Trigger: EventBridge, every 1 minute (PatternScannerSchedule).

For each symbol in config.SYMBOLS:
  1. Query the last LOOKBACK_CANDLES rows from StockQuotes (ordered by
     timestamp, most recent last).
  2. Run every candlestick + technical detection function (imported from
     the trading_core Lambda layer - see layers/trading-core/).
  3. For each result with confidence >= MIN_CONFIDENCE_SCORE, write one
     row to PatternsTable.

LAYER 4 UPDATE: all indicator/pattern logic that used to live inline in
this file has moved to the trading_core Lambda layer
(layers/trading-core/python/trading_core/) so lambdas/backtest/handler.py
can reuse it without duplicating a single line of detection logic. This
file now only imports from trading_core and config - no behavior change
from Layer 2.

This Lambda NEVER invokes another Lambda and NEVER touches Orders,
AuditLog, Signals, or any trading table - it only reads StockQuotes and
writes Patterns. Signal Engine is triggered independently by the
Patterns table's own DynamoDB Stream.
"""

import os
import time
import uuid
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key

from trading_core import indicators, patterns, utils

import config

dynamodb = boto3.resource("dynamodb")

STOCK_QUOTES_TABLE = os.environ["STOCK_QUOTES_TABLE"]
PATTERNS_TABLE = os.environ["PATTERNS_TABLE"]

quotes_table = dynamodb.Table(STOCK_QUOTES_TABLE)
patterns_table = dynamodb.Table(PATTERNS_TABLE)


# =============================================================================
# Data loading
# =============================================================================

def _load_candles(symbol: str, limit: int) -> list[dict]:
    resp = quotes_table.query(
        KeyConditionExpression=Key("symbol").eq(symbol),
        ScanIndexForward=False,  # newest first
        Limit=limit,
    )
    items = resp.get("Items", [])
    items.reverse()  # oldest -> newest for indicator math
    return utils.candles_from_dynamo(items)


# =============================================================================
# Main scan loop
# =============================================================================

def _write_pattern(symbol: str, pattern_name: str, pattern_type: str, direction: str, confidence: float, indicator_values: dict):
    now_ms = int(time.time() * 1000)
    patterns_table.put_item(
        Item={
            "symbol": symbol,
            "timestamp": str(now_ms),
            "pattern_id": str(uuid.uuid4()),
            "pattern_name": pattern_name,
            "pattern_type": pattern_type,  # CANDLESTICK | TECHNICAL
            "direction": direction,  # BULLISH | BEARISH | NEUTRAL
            "confidence": Decimal(str(round(confidence, 4))),
            "indicator_values": {k: Decimal(str(round(v, 6))) if isinstance(v, float) else v for k, v in indicator_values.items()},
        }
    )


def _scan_symbol(symbol: str, market: str) -> list[str]:
    written = []
    candles = _load_candles(symbol, config.LOOKBACK_CANDLES)
    if len(candles) < 3:
        return written  # not enough data yet for any detector

    price = candles[-1]["close"]
    rsi = indicators.calculate_rsi(candles, period=config.RSI_PERIOD)
    macd = indicators.calculate_macd(
        candles,
        fast_period=config.MACD_FAST_PERIOD,
        slow_period=config.MACD_SLOW_PERIOD,
        signal_period=config.MACD_SIGNAL_PERIOD,
    )
    volume_spike = patterns.detect_volume_spike(candles, multiplier=config.VOLUME_SPIKE_MULTIPLIER)
    indicator_values = {
        "price": price,
        "rsi": rsi if rsi is not None else 0.0,
        "macd": macd["histogram"] if macd else 0.0,
        "volume_ratio": volume_spike["details"].get("volume_ratio", 0.0),
    }

    # --- Candlestick patterns ---
    candlestick_checks = [
        ("DOJI", "NEUTRAL", patterns.detect_doji(candles, body_threshold=config.DOJI_BODY_THRESHOLD)),
        ("HAMMER", "BULLISH", patterns.detect_hammer(candles, lower_shadow_ratio=config.HAMMER_LOWER_SHADOW_RATIO)),
    ]
    engulfing = patterns.detect_engulfing(candles, body_ratio=config.ENGULFING_BODY_RATIO)
    if engulfing["detected"]:
        candlestick_checks.append(
            (engulfing["details"]["pattern_name"], "BULLISH" if "BULLISH" in engulfing["details"]["pattern_name"] else "BEARISH", engulfing)
        )
    star = patterns.detect_morning_evening_star(candles)
    if star["detected"]:
        candlestick_checks.append(
            (star["details"]["pattern_name"], "BULLISH" if star["details"]["pattern_name"] == "MORNING_STAR" else "BEARISH", star)
        )
    soldiers_crows = patterns.detect_three_soldiers_crows(candles)
    if soldiers_crows["detected"]:
        candlestick_checks.append(
            (
                soldiers_crows["details"]["pattern_name"],
                "BULLISH" if soldiers_crows["details"]["pattern_name"] == "THREE_WHITE_SOLDIERS" else "BEARISH",
                soldiers_crows,
            )
        )
    hs = patterns.detect_head_and_shoulders(candles)
    if hs["detected"]:
        candlestick_checks.append(("HEAD_AND_SHOULDERS", "BEARISH", hs))
    dtb = patterns.detect_double_top_bottom(candles, lookback=config.SUPPORT_RESISTANCE_LOOKBACK)
    if dtb["detected"]:
        candlestick_checks.append(
            (dtb["details"]["pattern_name"], "BEARISH" if dtb["details"]["pattern_name"] == "DOUBLE_TOP" else "BULLISH", dtb)
        )

    for pattern_name, direction, result in candlestick_checks:
        if result["detected"] and result["confidence"] >= config.MIN_CONFIDENCE_SCORE:
            _write_pattern(symbol, pattern_name, "CANDLESTICK", direction, result["confidence"], indicator_values)
            written.append(pattern_name)

    # --- Technical patterns ---
    if rsi is not None:
        if rsi <= config.RSI_OVERSOLD:
            _write_pattern(symbol, "RSI_OVERSOLD", "TECHNICAL", "BULLISH", 0.65, indicator_values)
            written.append("RSI_OVERSOLD")
        elif rsi >= config.RSI_OVERBOUGHT:
            _write_pattern(symbol, "RSI_OVERBOUGHT", "TECHNICAL", "BEARISH", 0.65, indicator_values)
            written.append("RSI_OVERBOUGHT")

    if macd is not None:
        bullish_cross = macd["prev_macd"] <= macd["prev_signal"] and macd["macd"] > macd["signal"]
        bearish_cross = macd["prev_macd"] >= macd["prev_signal"] and macd["macd"] < macd["signal"]
        if bullish_cross:
            _write_pattern(symbol, "MACD_BULLISH_CROSSOVER", "TECHNICAL", "BULLISH", 0.65, indicator_values)
            written.append("MACD_BULLISH_CROSSOVER")
        elif bearish_cross:
            _write_pattern(symbol, "MACD_BEARISH_CROSSOVER", "TECHNICAL", "BEARISH", 0.65, indicator_values)
            written.append("MACD_BEARISH_CROSSOVER")

    if volume_spike["detected"] and volume_spike["confidence"] >= config.MIN_CONFIDENCE_SCORE:
        _write_pattern(symbol, "VOLUME_SPIKE", "TECHNICAL", "NEUTRAL", volume_spike["confidence"], indicator_values)
        written.append("VOLUME_SPIKE")

    sr = patterns.detect_support_resistance(candles, lookback=config.SUPPORT_RESISTANCE_LOOKBACK)
    if sr["detected"]:
        resistance = sr["details"]["resistance"]
        support = sr["details"]["support"]
        if price > resistance:
            _write_pattern(symbol, "RESISTANCE_BREAKOUT", "TECHNICAL", "BULLISH", 0.7, indicator_values)
            written.append("RESISTANCE_BREAKOUT")
        elif price < support:
            _write_pattern(symbol, "SUPPORT_BREAKDOWN", "TECHNICAL", "BEARISH", 0.7, indicator_values)
            written.append("SUPPORT_BREAKDOWN")

    bollinger = indicators.calculate_bollinger(candles, std_dev=config.BOLLINGER_STD_DEV)
    if bollinger is not None:
        if price >= bollinger["upper"]:
            _write_pattern(symbol, "BOLLINGER_UPPER_BREAKOUT", "TECHNICAL", "BEARISH", 0.6, indicator_values)
            written.append("BOLLINGER_UPPER_BREAKOUT")
        elif price <= bollinger["lower"]:
            _write_pattern(symbol, "BOLLINGER_LOWER_BREAKOUT", "TECHNICAL", "BULLISH", 0.6, indicator_values)
            written.append("BOLLINGER_LOWER_BREAKOUT")

    return written


def handler(event, context):
    summary = {}
    errors = []
    for symbol, market in config.SYMBOLS:
        try:
            written = _scan_symbol(symbol, market)
            summary[symbol] = written
        except Exception as e:  # noqa: BLE001 - one bad symbol never blocks the rest
            errors.append({"symbol": symbol, "error": str(e)})
            print(f"Error scanning {symbol}: {e}")

    result = {"patterns_written": summary, "errors": errors}
    print(result)
    return result
