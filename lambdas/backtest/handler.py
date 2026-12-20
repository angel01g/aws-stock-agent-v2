"""
PAPER TRADING ONLY. Not financial advice.
Trading involves risk of loss.

lambdas/backtest/handler.py
--------------------------------
Trigger: API Gateway REST (POST /backtest). No Cognito authorizer yet
(Layer 5 adds one to this exact route).

Request body:
  {
    "symbols": ["AAPL", ...],
    "startDate": "YYYY-MM-DD",
    "endDate": "YYYY-MM-DD",
    "overrides": {RSI_OVERSOLD, RSI_OVERBOUGHT, VOLUME_SPIKE_MULTIPLIER,
                  STOP_LOSS_PCT, TAKE_PROFIT_PCT, POSITION_SIZE_PCT}
  }

NO-LOOK-AHEAD-BIAS GUARANTEE: at simulation step i, pattern/signal
detection is run ONLY on candles[0:i+1] - the slice up to and including
the current candle. Nothing later in the series is visible to the
detectors or the entry/exit logic at that step. This is enforced
structurally (see _run_backtest_for_symbol's loop - it always slices
`candles[: i + 1]` before calling into trading_core, never the full
`candles` list) rather than just documented; review that loop carefully
if you ever modify this file, since a single `candles` (full list)
reference in the wrong place silently reintroduces look-ahead bias.
"""

import json
import os
import time
import uuid
from decimal import Decimal
from datetime import datetime, timedelta

import boto3

from trading_core import indicators, patterns, utils

import config

dynamodb = boto3.resource("dynamodb")
athena = boto3.client("athena")
s3 = boto3.client("s3")

BACKTEST_RESULTS_TABLE = os.environ["BACKTEST_RESULTS_TABLE"]
ATHENA_WORKGROUP = os.environ["ATHENA_WORKGROUP"]
ATHENA_DATABASE = os.environ["ATHENA_DATABASE"]
ATHENA_RESULTS_BUCKET = os.environ["ATHENA_RESULTS_BUCKET"]
RESULTS_TTL_DAYS = 30

results_table = dynamodb.Table(BACKTEST_RESULTS_TABLE)

CORS_HEADERS = {
    "Access-Control-Allow-Origin": os.environ.get("CORS_ALLOW_ORIGIN", "*"),
    "Access-Control-Allow-Headers": "Content-Type,Authorization",
    "Access-Control-Allow-Methods": "POST,OPTIONS",
}


class DecimalEncoder(json.JSONEncoder):
    def default(self, o):
        if isinstance(o, Decimal):
            return float(o)
        return super().default(o)


def _response(status_code: int, body: dict):
    return {
        "statusCode": status_code,
        "headers": {**CORS_HEADERS, "Content-Type": "application/json"},
        "body": json.dumps(body, cls=DecimalEncoder),
    }


# =============================================================================
# Request validation
# =============================================================================

def _validate_request(body: dict) -> tuple[bool, str]:
    symbols = body.get("symbols")
    start_date = body.get("startDate")
    end_date = body.get("endDate")

    if not symbols or not isinstance(symbols, list):
        return False, "symbols must be a non-empty array"
    for s in symbols:
        if not utils.validate_symbol(s, config.ALLOWED_SYMBOLS):
            return False, f"symbol '{s}' is not in the allowed list"

    try:
        start = datetime.strptime(start_date, "%Y-%m-%d")
        end = datetime.strptime(end_date, "%Y-%m-%d")
    except (TypeError, ValueError):
        return False, "startDate and endDate must be YYYY-MM-DD"

    if end <= start:
        return False, "endDate must be after startDate"
    if (end - start) > timedelta(days=config.MAX_DATE_RANGE_DAYS):
        return False, f"date range cannot exceed {config.MAX_DATE_RANGE_DAYS} days"

    overrides = body.get("overrides", {}) or {}
    if not isinstance(overrides, dict):
        return False, "overrides must be an object"
    for key in overrides:
        if key not in config.ALLOWED_OVERRIDE_KEYS:
            return False, f"override key '{key}' is not recognized"

    return True, ""


# =============================================================================
# Athena query execution
# =============================================================================

def _run_athena_query(symbol: str, start_date: str, end_date: str) -> list[dict]:
    query = f"""
        SELECT timestamp, open, high, low, close, volume
        FROM {ATHENA_DATABASE}.ohlcv
        WHERE symbol = '{symbol}'
          AND date BETWEEN '{start_date}' AND '{end_date}'
        ORDER BY timestamp ASC
    """
    start_resp = athena.start_query_execution(
        QueryString=query,
        QueryExecutionContext={"Database": ATHENA_DATABASE},
        WorkGroup=ATHENA_WORKGROUP,
    )
    query_execution_id = start_resp["QueryExecutionId"]

    for _ in range(config.ATHENA_MAX_POLLS):
        status_resp = athena.get_query_execution(QueryExecutionId=query_execution_id)
        state = status_resp["QueryExecution"]["Status"]["State"]
        if state in ("SUCCEEDED", "FAILED", "CANCELLED"):
            break
        time.sleep(config.ATHENA_POLL_INTERVAL_S)
    else:
        raise TimeoutError("Athena query timed out")

    if state != "SUCCEEDED":
        reason = status_resp["QueryExecution"]["Status"].get("StateChangeReason", "unknown error")
        raise RuntimeError(f"Athena query failed: {reason}")

    results = []
    paginator = athena.get_paginator("get_query_results")
    first_page = True
    for page in paginator.paginate(QueryExecutionId=query_execution_id):
        rows = page["ResultSet"]["Rows"]
        for row in rows[1:] if first_page else rows:  # skip header row on first page only
            data = [col.get("VarCharValue") for col in row["Data"]]
            results.append(
                {
                    "timestamp": int(data[0]),
                    "open": float(data[1]),
                    "high": float(data[2]),
                    "low": float(data[3]),
                    "close": float(data[4]),
                    "volume": float(data[5]) if data[5] else 0.0,
                }
            )
        first_page = False
    return results


# =============================================================================
# Signal rule evaluation (mirrors signal-engine/config.py SIGNAL_RULES,
# but evaluated locally per-step rather than via DynamoDB Stream)
# =============================================================================

def _detect_patterns_at_step(window: list[dict], overrides: dict) -> dict:
    """Run every trading_core detector against the candle window ending
    at the current step (window = candles[0:i+1], never the full series).
    Returns a dict of pattern_name -> detection result, plus indicator
    values, mirroring what pattern-scanner/signal-engine see live."""
    rsi_oversold = overrides.get("RSI_OVERSOLD", config.RSI_OVERSOLD)
    rsi_overbought = overrides.get("RSI_OVERBOUGHT", config.RSI_OVERBOUGHT)
    volume_spike_multiplier = overrides.get("VOLUME_SPIKE_MULTIPLIER", config.VOLUME_SPIKE_MULTIPLIER)

    rsi = indicators.calculate_rsi(window)
    macd = indicators.calculate_macd(window)
    volume_spike = patterns.detect_volume_spike(window, multiplier=volume_spike_multiplier)
    engulfing = patterns.detect_engulfing(window)
    sr = patterns.detect_support_resistance(window)
    star = patterns.detect_morning_evening_star(window)

    detected = set()
    if rsi is not None and rsi <= rsi_oversold:
        detected.add("RSI_OVERSOLD")
    if rsi is not None and rsi >= rsi_overbought:
        detected.add("RSI_OVERBOUGHT")
    if engulfing["detected"]:
        detected.add(engulfing["details"]["pattern_name"])
    if macd is not None:
        if macd["prev_macd"] <= macd["prev_signal"] and macd["macd"] > macd["signal"]:
            detected.add("MACD_BULLISH_CROSSOVER")
        elif macd["prev_macd"] >= macd["prev_signal"] and macd["macd"] < macd["signal"]:
            detected.add("MACD_BEARISH_CROSSOVER")
    if volume_spike["detected"]:
        detected.add("VOLUME_SPIKE")
    if sr["detected"]:
        price = window[-1]["close"]
        if price > sr["details"]["resistance"]:
            detected.add("RESISTANCE_BREAKOUT")
        elif price < sr["details"]["support"]:
            detected.add("SUPPORT_BREAKDOWN")
    if star["detected"]:
        detected.add(star["details"]["pattern_name"])

    return {
        "detected_patterns": detected,
        "rsi": rsi,
        "macd": macd["histogram"] if macd else None,
        "volume_ratio": volume_spike["details"].get("volume_ratio"),
    }


def _evaluate_signal(detected_patterns: set) -> tuple[str, str] | None:
    """Same rule set as signal-engine/config.py SIGNAL_RULES, evaluated
    inline. Returns (side, rule_name) for the first matching rule, or
    None. Order matches signal-engine's rule list order."""
    if "RSI_OVERSOLD" in detected_patterns and "BULLISH_ENGULFING" in detected_patterns:
        return "BUY", "RSI_OVERSOLD_ENGULFING_BUY"
    if "RSI_OVERBOUGHT" in detected_patterns and "BEARISH_ENGULFING" in detected_patterns:
        return "SELL", "RSI_OVERBOUGHT_ENGULFING_SELL"
    if "MACD_BULLISH_CROSSOVER" in detected_patterns and "VOLUME_SPIKE" in detected_patterns:
        return "BUY", "MACD_CROSSOVER_VOLUME_BUY"
    if "MACD_BEARISH_CROSSOVER" in detected_patterns and "VOLUME_SPIKE" in detected_patterns:
        return "SELL", "MACD_CROSSOVER_VOLUME_SELL"
    if "RESISTANCE_BREAKOUT" in detected_patterns:
        return "BUY", "RESISTANCE_BREAK_BUY"
    if "SUPPORT_BREAKDOWN" in detected_patterns:
        return "SELL", "SUPPORT_BREAK_SELL"
    if "MORNING_STAR" in detected_patterns:
        return "BUY", "MORNING_STAR_BUY"
    if "EVENING_STAR" in detected_patterns:
        return "SELL", "EVENING_STAR_SELL"
    return None


# =============================================================================
# Simulation engine
# =============================================================================

def _run_backtest_for_symbol(symbol: str, candles: list[dict], overrides: dict, run_id: str) -> dict:
    capital = config.STARTING_CAPITAL
    equity_curve = []
    trade_list = []
    position = None  # {side, entry_price, entry_ts, entry_index, rule}

    stop_loss_pct = overrides.get("STOP_LOSS_PCT", config.STOP_LOSS_PCT)
    take_profit_pct = overrides.get("TAKE_PROFIT_PCT", config.TAKE_PROFIT_PCT)
    position_size_pct = overrides.get("POSITION_SIZE_PCT", config.POSITION_SIZE_PCT)

    for i, candle in enumerate(candles):
        # STRICT no-look-ahead: only candles[0:i+1] is ever passed to a
        # detector or used for entry/exit decisions at this step.
        window = candles[: i + 1]

        if position is None:
            context = _detect_patterns_at_step(window, overrides)
            signal = _evaluate_signal(context["detected_patterns"])
            if signal:
                side, rule_name = signal
                entry_price_raw = candle["close"]
                slippage_mult = (1 + config.SLIPPAGE_PCT) if side == "BUY" else (1 - config.SLIPPAGE_PCT)
                entry_price = entry_price_raw * slippage_mult
                position = {
                    "side": side,
                    "entry_price": entry_price,
                    "entry_ts": candle["timestamp"],
                    "entry_index": i,
                    "rule": rule_name,
                }
        else:
            exit_reason = None
            exit_price_raw = None

            if position["side"] == "BUY":
                stop_price = position["entry_price"] * (1 - stop_loss_pct)
                target_price = position["entry_price"] * (1 + take_profit_pct)
                if candle["low"] <= stop_price:
                    exit_reason, exit_price_raw = "STOP_LOSS", stop_price
                elif candle["high"] >= target_price:
                    exit_reason, exit_price_raw = "TAKE_PROFIT", target_price
            else:  # SELL (short)
                stop_price = position["entry_price"] * (1 + stop_loss_pct)
                target_price = position["entry_price"] * (1 - take_profit_pct)
                if candle["high"] >= stop_price:
                    exit_reason, exit_price_raw = "STOP_LOSS", stop_price
                elif candle["low"] <= target_price:
                    exit_reason, exit_price_raw = "TAKE_PROFIT", target_price

            if exit_reason is None and (i - position["entry_index"]) >= config.MAX_HOLD_CANDLES:
                exit_reason, exit_price_raw = "MAX_HOLD", candle["close"]

            if exit_reason:
                exit_slippage_mult = (1 - config.SLIPPAGE_PCT) if position["side"] == "BUY" else (1 + config.SLIPPAGE_PCT)
                exit_price = exit_price_raw * exit_slippage_mult

                position_value = capital * position_size_pct
                qty = position_value / position["entry_price"] if position["entry_price"] else 0

                if position["side"] == "BUY":
                    gross_pnl = (exit_price - position["entry_price"]) * qty
                else:
                    gross_pnl = (position["entry_price"] - exit_price) * qty

                commission = (position["entry_price"] * qty + exit_price * qty) * config.COMMISSION_PCT
                net_pnl = gross_pnl - commission
                capital += net_pnl

                trade_list.append(
                    {
                        "entryTime": position["entry_ts"],
                        "exitTime": candle["timestamp"],
                        "side": position["side"],
                        "entryPrice": round(position["entry_price"], 4),
                        "exitPrice": round(exit_price, 4),
                        "pnl": round(net_pnl, 2),
                        "exitReason": exit_reason,
                        "ruleTriggered": position["rule"],
                    }
                )
                position = None

        equity_curve.append({"timestamp": candle["timestamp"], "equity": round(capital, 2)})

    total_trades = len(trade_list)
    wins = [t for t in trade_list if t["pnl"] > 0]
    win_rate_pct = (len(wins) / total_trades * 100) if total_trades else 0.0
    total_return_pct = ((capital - config.STARTING_CAPITAL) / config.STARTING_CAPITAL) * 100

    # Max drawdown
    peak = config.STARTING_CAPITAL
    max_drawdown_pct = 0.0
    for point in equity_curve:
        peak = max(peak, point["equity"])
        drawdown = (peak - point["equity"]) / peak * 100 if peak else 0
        max_drawdown_pct = max(max_drawdown_pct, drawdown)

    # Sharpe ratio (annualised, risk-free=0) - approximated from per-trade
    # returns since this is a trade-driven, not daily-bar, simulation.
    sharpe_ratio = None
    if total_trades > 1:
        returns = [t["pnl"] / config.STARTING_CAPITAL for t in trade_list]
        mean_return = sum(returns) / len(returns)
        variance = sum((r - mean_return) ** 2 for r in returns) / len(returns)
        stdev = variance ** 0.5
        if stdev > 0:
            # Annualise assuming ~252 trading days, trades-per-day approximated
            # from MAX_HOLD_CANDLES/total candles - this is a rough estimate,
            # not a rigorous daily-return-based Sharpe calculation.
            sharpe_ratio = round((mean_return / stdev) * (252 ** 0.5), 4)

    avg_hold_candles = None
    if total_trades:
        total_hold = 0
        for t in trade_list:
            # entryTime/exitTime are epoch ms; approximate hold length in
            # candles using 60_000 ms per 1-minute candle.
            total_hold += (t["exitTime"] - t["entryTime"]) / 60_000
        avg_hold_candles = round(total_hold / total_trades, 1)

    result = {
        "runId": run_id,
        "symbol": symbol,
        "totalReturnPct": round(total_return_pct, 2),
        "winRatePct": round(win_rate_pct, 2),
        "maxDrawdownPct": round(max_drawdown_pct, 2),
        "sharpeRatio": sharpe_ratio,
        "totalTrades": total_trades,
        "avgHoldCandles": avg_hold_candles,
        "equityCurve": equity_curve,
        "tradeList": trade_list,
    }
    if total_trades < config.MIN_TRADES_FOR_VALID:
        result["warning"] = (
            f"Only {total_trades} trades generated (minimum {config.MIN_TRADES_FOR_VALID} "
            "recommended for a statistically meaningful result). Treat these metrics with caution."
        )
    return result


def _store_result(run_id: str, symbol: str, start_date: str, end_date: str, result: dict):
    expiry = int(time.time()) + RESULTS_TTL_DAYS * 24 * 3600
    results_table.put_item(
        Item={
            "runId": run_id,
            "symbol": symbol,
            "startDate": start_date,
            "endDate": end_date,
            "totalReturnPct": Decimal(str(result["totalReturnPct"])),
            "winRatePct": Decimal(str(result["winRatePct"])),
            "maxDrawdownPct": Decimal(str(result["maxDrawdownPct"])),
            "sharpeRatio": Decimal(str(result["sharpeRatio"])) if result["sharpeRatio"] is not None else None,
            "totalTrades": result["totalTrades"],
            "avgHoldCandles": Decimal(str(result["avgHoldCandles"])) if result["avgHoldCandles"] is not None else None,
            "expiry": expiry,
        }
    )


def handler(event, context):
    try:
        body = json.loads(event.get("body") or "{}")
    except json.JSONDecodeError:
        return _response(400, {"error": "invalid JSON body"})

    valid, error_msg = _validate_request(body)
    if not valid:
        return _response(400, {"error": error_msg})

    symbols = body["symbols"]
    start_date = body["startDate"]
    end_date = body["endDate"]
    overrides = body.get("overrides", {}) or {}
    run_id = str(uuid.uuid4())

    results = []
    for symbol in symbols:
        try:
            candles = _run_athena_query(symbol, start_date, end_date)
        except Exception as e:  # noqa: BLE001
            print(f"Athena query failed for {symbol}: {e}")
            results.append({"symbol": symbol, "error": "failed to retrieve historical data"})
            continue

        if len(candles) < 20:
            results.append({"symbol": symbol, "error": "insufficient historical data for this date range"})
            continue

        try:
            result = _run_backtest_for_symbol(symbol, candles, overrides, run_id)
            _store_result(run_id, symbol, start_date, end_date, result)
            results.append(result)
        except Exception as e:  # noqa: BLE001
            print(f"Backtest simulation failed for {symbol}: {e}")
            results.append({"symbol": symbol, "error": "simulation failed"})

    return _response(200, {"runId": run_id, "startDate": start_date, "endDate": end_date, "results": results})
