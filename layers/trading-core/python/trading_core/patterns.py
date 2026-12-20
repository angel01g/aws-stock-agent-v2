"""
PAPER TRADING ONLY. Not financial advice.
Trading involves risk of loss.

layers/trading-core/python/trading_core/patterns.py
---------------------------------------------------------
All candlestick + technical pattern detectors, extracted verbatim from
lambdas/pattern-scanner/handler.py (Layer 2) with NO logic changes -
only the import source changed and config constants became function
parameters with the same defaults, so backtest can pass threshold
overrides without duplicating any detection logic.

Each detector returns {"detected": bool, "confidence": float, "details": dict}.
"""

from . import indicators as _indicators

# --- Defaults mirror lambdas/pattern-scanner/config.py exactly ---
DOJI_BODY_THRESHOLD_DEFAULT = 0.001
HAMMER_LOWER_SHADOW_RATIO_DEFAULT = 2.0
ENGULFING_BODY_RATIO_DEFAULT = 1.0
VOLUME_SPIKE_MULTIPLIER_DEFAULT = 2.0
SUPPORT_RESISTANCE_LOOKBACK_DEFAULT = 20


# =============================================================================
# Technical detectors
# =============================================================================

def detect_support_resistance(candles: list[dict], lookback: int = SUPPORT_RESISTANCE_LOOKBACK_DEFAULT) -> dict:
    window = candles[-lookback:]
    if len(window) < 5:
        return {"detected": False, "confidence": 0.0, "details": {}}
    highs = [c["high"] for c in window]
    lows = [c["low"] for c in window]
    resistance = max(highs)
    support = min(lows)
    current_price = candles[-1]["close"]
    return {
        "detected": True,
        "confidence": 0.7,
        "details": {"support": support, "resistance": resistance, "current_price": current_price},
    }


def detect_volume_spike(candles: list[dict], multiplier: float = VOLUME_SPIKE_MULTIPLIER_DEFAULT) -> dict:
    if len(candles) < 11:
        return {"detected": False, "confidence": 0.0, "details": {}}
    recent_volume = candles[-1]["volume"]
    avg_volume = sum(c["volume"] for c in candles[-11:-1]) / 10
    if avg_volume == 0:
        return {"detected": False, "confidence": 0.0, "details": {}}
    ratio = recent_volume / avg_volume
    detected = ratio >= multiplier
    confidence = min(1.0, ratio / (multiplier * 2)) if detected else 0.0
    return {"detected": detected, "confidence": confidence, "details": {"volume_ratio": ratio}}


# =============================================================================
# Candlestick detectors
# =============================================================================

def detect_doji(candles: list[dict], body_threshold: float = DOJI_BODY_THRESHOLD_DEFAULT) -> dict:
    if not candles:
        return {"detected": False, "confidence": 0.0, "details": {}}
    c = candles[-1]
    body = abs(c["close"] - c["open"])
    price = c["close"] or 1.0
    body_pct = body / price
    detected = body_pct <= body_threshold
    confidence = 1.0 - (body_pct / body_threshold) if detected else 0.0
    return {"detected": detected, "confidence": max(0.0, min(1.0, confidence)), "details": {"body_pct": body_pct}}


def detect_hammer(candles: list[dict], lower_shadow_ratio: float = HAMMER_LOWER_SHADOW_RATIO_DEFAULT) -> dict:
    if not candles:
        return {"detected": False, "confidence": 0.0, "details": {}}
    c = candles[-1]
    body = abs(c["close"] - c["open"])
    lower_shadow = min(c["open"], c["close"]) - c["low"]
    upper_shadow = c["high"] - max(c["open"], c["close"])
    if body == 0:
        return {"detected": False, "confidence": 0.0, "details": {}}
    is_hammer = lower_shadow >= body * lower_shadow_ratio and upper_shadow < body
    confidence = min(1.0, (lower_shadow / body) / (lower_shadow_ratio * 1.5)) if is_hammer else 0.0
    direction = "BULLISH" if c["close"] >= c["open"] else "BEARISH"
    return {
        "detected": is_hammer,
        "confidence": confidence,
        "details": {"lower_shadow": lower_shadow, "body": body, "direction_hint": direction},
    }


def detect_engulfing(candles: list[dict], body_ratio: float = ENGULFING_BODY_RATIO_DEFAULT) -> dict:
    if len(candles) < 2:
        return {"detected": False, "confidence": 0.0, "details": {}}
    prev, cur = candles[-2], candles[-1]
    prev_body = abs(prev["close"] - prev["open"])
    cur_body = abs(cur["close"] - cur["open"])
    if prev_body == 0:
        return {"detected": False, "confidence": 0.0, "details": {}}

    bullish = (
        prev["close"] < prev["open"]
        and cur["close"] > cur["open"]
        and cur["open"] <= prev["close"]
        and cur["close"] >= prev["open"]
    )
    bearish = (
        prev["close"] > prev["open"]
        and cur["close"] < cur["open"]
        and cur["open"] >= prev["close"]
        and cur["close"] <= prev["open"]
    )
    detected = bullish or bearish
    engulf_ratio = cur_body / prev_body if prev_body else 0
    confidence = min(1.0, engulf_ratio / (body_ratio * 1.5)) if detected else 0.0
    pattern_name = "BULLISH_ENGULFING" if bullish else ("BEARISH_ENGULFING" if bearish else None)
    return {
        "detected": detected,
        "confidence": confidence,
        "details": {"pattern_name": pattern_name, "engulf_ratio": engulf_ratio},
    }


def detect_morning_evening_star(candles: list[dict]) -> dict:
    if len(candles) < 3:
        return {"detected": False, "confidence": 0.0, "details": {}}
    c1, c2, c3 = candles[-3], candles[-2], candles[-1]
    c1_body = abs(c1["close"] - c1["open"])
    c2_body = abs(c2["close"] - c2["open"])

    small_middle = c2_body < c1_body * 0.5

    morning_star = (
        c1["close"] < c1["open"]
        and small_middle
        and c3["close"] > c3["open"]
        and c3["close"] > (c1["open"] + c1["close"]) / 2
    )
    evening_star = (
        c1["close"] > c1["open"]
        and small_middle
        and c3["close"] < c3["open"]
        and c3["close"] < (c1["open"] + c1["close"]) / 2
    )
    detected = morning_star or evening_star
    confidence = 0.75 if detected else 0.0
    pattern_name = "MORNING_STAR" if morning_star else ("EVENING_STAR" if evening_star else None)
    return {"detected": detected, "confidence": confidence, "details": {"pattern_name": pattern_name}}


def detect_three_soldiers_crows(candles: list[dict]) -> dict:
    if len(candles) < 3:
        return {"detected": False, "confidence": 0.0, "details": {}}
    c1, c2, c3 = candles[-3], candles[-2], candles[-1]

    three_soldiers = (
        c1["close"] > c1["open"]
        and c2["close"] > c2["open"]
        and c3["close"] > c3["open"]
        and c2["close"] > c1["close"]
        and c3["close"] > c2["close"]
        and c2["open"] > c1["open"]
        and c3["open"] > c2["open"]
    )
    three_crows = (
        c1["close"] < c1["open"]
        and c2["close"] < c2["open"]
        and c3["close"] < c3["open"]
        and c2["close"] < c1["close"]
        and c3["close"] < c2["close"]
        and c2["open"] < c1["open"]
        and c3["open"] < c2["open"]
    )
    detected = three_soldiers or three_crows
    confidence = 0.7 if detected else 0.0
    pattern_name = "THREE_WHITE_SOLDIERS" if three_soldiers else ("THREE_BLACK_CROWS" if three_crows else None)
    return {"detected": detected, "confidence": confidence, "details": {"pattern_name": pattern_name}}


def detect_head_and_shoulders(candles: list[dict]) -> dict:
    """Simplified heuristic - see Layer 2 note. Confidence intentionally
    kept below typical MIN_CONFIDENCE_SCORE thresholds (0.55) pending real
    pivot/swing-point detection. Carried over unchanged from Layer 2."""
    window = candles[-15:]
    if len(window) < 15:
        return {"detected": False, "confidence": 0.0, "details": {}}
    highs = [c["high"] for c in window]
    third = len(highs) // 3
    left_peak = max(highs[:third])
    head_peak = max(highs[third : 2 * third])
    right_peak = max(highs[2 * third :])

    is_head_and_shoulders = (
        head_peak > left_peak
        and head_peak > right_peak
        and abs(left_peak - right_peak) / max(left_peak, right_peak) < 0.03
    )
    confidence = 0.55 if is_head_and_shoulders else 0.0
    return {
        "detected": is_head_and_shoulders,
        "confidence": confidence,
        "details": {"left_shoulder": left_peak, "head": head_peak, "right_shoulder": right_peak},
    }


def detect_double_top_bottom(candles: list[dict], lookback: int = SUPPORT_RESISTANCE_LOOKBACK_DEFAULT) -> dict:
    """Simplified heuristic - see Layer 2 note. Same conservative
    confidence (0.55) carried over unchanged."""
    window = candles[-lookback:]
    if len(window) < 10:
        return {"detected": False, "confidence": 0.0, "details": {}}
    highs = sorted((c["high"] for c in window), reverse=True)
    lows = sorted(c["low"] for c in window)

    top1, top2 = highs[0], highs[1]
    bottom1, bottom2 = lows[0], lows[1]

    double_top = abs(top1 - top2) / max(top1, top2) < 0.015
    double_bottom = abs(bottom1 - bottom2) / max(bottom1, bottom2) < 0.015

    detected = double_top or double_bottom
    confidence = 0.55 if detected else 0.0
    pattern_name = "DOUBLE_TOP" if double_top else ("DOUBLE_BOTTOM" if double_bottom else None)
    return {"detected": detected, "confidence": confidence, "details": {"pattern_name": pattern_name}}
