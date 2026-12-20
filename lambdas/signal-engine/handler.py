"""
PAPER TRADING ONLY. Not financial advice.
Signals are informational only.

lambdas/signal-engine/handler.py
------------------------------------
Trigger: DynamoDB Stream on PatternsTable, INSERT events only (filtered
at the event-source-mapping level in infra/03-events.yaml).

For each new pattern record in the stream batch:
  1. Gather "context" - other recent patterns for the same symbol within
     CONTEXT_WINDOW_MINUTES, so multi-condition rules (e.g. "RSI oversold
     AND bullish engulfing") can be evaluated even though RSI_OVERSOLD and
     BULLISH_ENGULFING are written as separate PatternsTable rows.
  2. Evaluate every rule in config.SIGNAL_RULES against the triggering
     pattern + its context.
  3. For each rule whose conditions are satisfied:
       a. Build the Bedrock prompt and call Claude 3 Haiku for a short
          plain-English reasoning string (never skips the signal write if
          Bedrock fails - see _get_ai_reasoning).
       b. Write a row to SignalsTable.
       c. Publish an SNS alert.

HARD BOUNDARIES (enforced by both code and IAM - see 02-iam-roles.yaml):
  - This Lambda NEVER touches the Orders table.
  - This Lambda NEVER calls a broker API.
  - This Lambda has no Secrets Manager permissions at all.
  - The Bedrock prompt explicitly instructs "Do not give financial advice."
"""

import json
import os
import time
import uuid
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key

import config

dynamodb = boto3.resource("dynamodb")
bedrock_runtime = boto3.client("bedrock-runtime")
sns = boto3.client("sns")

PATTERNS_TABLE = os.environ["PATTERNS_TABLE"]
SIGNALS_TABLE = os.environ["SIGNALS_TABLE"]
SNS_TOPIC_ARN = os.environ["SNS_TOPIC_ARN"]

patterns_table = dynamodb.Table(PATTERNS_TABLE)
signals_table = dynamodb.Table(SIGNALS_TABLE)


def _deserialize_stream_image(image: dict) -> dict:
    """Convert a DynamoDB Stream NEW_IMAGE (typed attribute-value map) into
    a plain dict with native Python types."""
    from boto3.dynamodb.types import TypeDeserializer

    deserializer = TypeDeserializer()
    return {k: deserializer.deserialize(v) for k, v in image.items()}


def _get_context_patterns(symbol: str, around_timestamp_ms: int) -> list[dict]:
    window_ms = config.CONTEXT_WINDOW_MINUTES * 60 * 1000
    low = str(around_timestamp_ms - window_ms)
    high = str(around_timestamp_ms + window_ms)
    resp = patterns_table.query(
        KeyConditionExpression=Key("symbol").eq(symbol) & Key("timestamp").between(low, high),
    )
    return resp.get("Items", [])


def _resolve_threshold(value):
    """Rule condition 'value' fields reference named constants
    (e.g. "RSI_OVERSOLD") rather than hardcoding numbers inline."""
    if isinstance(value, str) and hasattr(config, value):
        return getattr(config, value)
    return value


def _condition_met(condition: dict, triggering_pattern: dict, context_patterns: list[dict], indicator_values: dict) -> bool:
    if "pattern" in condition:
        wanted = condition["pattern"]
        if triggering_pattern.get("pattern_name") == wanted:
            return True
        return any(p.get("pattern_name") == wanted for p in context_patterns)

    if "indicator" in condition:
        indicator_name = condition["indicator"]
        op = condition["op"]
        threshold = _resolve_threshold(condition["value"])
        actual = indicator_values.get(indicator_name)
        if actual is None:
            return False
        actual = float(actual)
        if op == "lt":
            return actual < threshold
        if op == "gt":
            return actual > threshold
        if op == "lte":
            return actual <= threshold
        if op == "gte":
            return actual >= threshold
        if op == "eq":
            return actual == threshold

    return False


def _evaluate_rules(triggering_pattern: dict, context_patterns: list[dict]) -> list[dict]:
    indicator_values = triggering_pattern.get("indicator_values", {}) or {}
    matched = []
    for rule in config.SIGNAL_RULES:
        if all(_condition_met(c, triggering_pattern, context_patterns, indicator_values) for c in rule["conditions"]):
            matched.append(rule)
    return matched


def _get_ai_reasoning(symbol: str, pattern_name: str, timestamp: str, indicator_values: dict) -> str:
    """Calls Bedrock Claude 3 Haiku for a short reasoning string. Wrapped
    in try/except per spec: the signal is written either way, with a
    fallback string if Bedrock is unavailable or errors."""
    prompt = config.BEDROCK_PROMPT_TEMPLATE.format(
        pattern_name=pattern_name,
        symbol=symbol,
        timestamp=timestamp,
        rsi=indicator_values.get("rsi", "n/a"),
        macd=indicator_values.get("macd", "n/a"),
        volume_ratio=indicator_values.get("volume_ratio", "n/a"),
        price=indicator_values.get("price", "n/a"),
    )
    try:
        body = {
            "anthropic_version": "bedrock-2023-05-31",
            "max_tokens": config.BEDROCK_MAX_TOKENS,
            "messages": [{"role": "user", "content": prompt}],
        }
        resp = bedrock_runtime.invoke_model(
            modelId=config.BEDROCK_MODEL_ID,
            body=json.dumps(body),
        )
        payload = json.loads(resp["body"].read())
        content_blocks = payload.get("content", [])
        text = "".join(b.get("text", "") for b in content_blocks if b.get("type") == "text")
        return text.strip() or config.BEDROCK_TIMEOUT_FALLBACK_TEXT
    except Exception as e:  # noqa: BLE001 - never block the signal write on an AI failure
        print(f"Bedrock call failed: {e}")
        return config.BEDROCK_TIMEOUT_FALLBACK_TEXT


def _publish_sns_alert(symbol: str, side: str, rule_name: str, pattern_name: str, confidence: float, ai_reasoning: str):
    emoji = "🟢" if side == "BUY" else "🔴"
    subject = f"{emoji} {side} Signal: {symbol}"[:100]  # SNS subject max length
    message = (
        f"{side} signal for {symbol}\n"
        f"Rule: {rule_name}\n"
        f"Pattern: {pattern_name}\n"
        f"Confidence: {confidence:.0%}\n\n"
        f"{ai_reasoning}\n\n"
        f"--\n"
        f"PAPER TRADING ONLY. Not financial advice. Signals are informational only."
    )
    sns.publish(TopicArn=SNS_TOPIC_ARN, Subject=subject, Message=message)


def _write_signal(symbol: str, timestamp: str, side: str, rule_name: str, pattern_name: str, confidence: float, ai_reasoning: str, indicator_values: dict):
    signals_table.put_item(
        Item={
            "symbol": symbol,
            "timestamp": timestamp,
            "signal_id": str(uuid.uuid4()),
            "side": side,
            "rule_name": rule_name,
            "pattern_name": pattern_name,
            "confidence": Decimal(str(round(confidence, 4))),
            "ai_reasoning": ai_reasoning,
            "indicator_values": {
                k: (Decimal(str(round(v, 6))) if isinstance(v, float) else v) for k, v in indicator_values.items()
            },
            "status": "PENDING",  # PENDING until an order is placed against this signal
        }
    )


def _process_pattern_record(pattern: dict) -> list[str]:
    symbol = pattern["symbol"]
    timestamp = pattern["timestamp"]
    pattern_name = pattern.get("pattern_name", "")
    confidence = float(pattern.get("confidence", 0))
    indicator_values = pattern.get("indicator_values", {}) or {}

    context_patterns = _get_context_patterns(symbol, int(timestamp))
    matched_rules = _evaluate_rules(pattern, context_patterns)

    fired = []
    for rule in matched_rules:
        ai_reasoning = _get_ai_reasoning(symbol, pattern_name, timestamp, indicator_values)
        _write_signal(
            symbol=symbol,
            timestamp=timestamp,
            side=rule["side"],
            rule_name=rule["name"],
            pattern_name=pattern_name,
            confidence=confidence,
            ai_reasoning=ai_reasoning,
            indicator_values=indicator_values,
        )
        _publish_sns_alert(symbol, rule["side"], rule["name"], pattern_name, confidence, ai_reasoning)
        fired.append(rule["name"])

    return fired


def handler(event, context):
    processed = 0
    signals_fired = []
    errors = []

    for record in event.get("Records", []):
        if record.get("eventName") != "INSERT":
            continue  # defense in depth - FilterCriteria already restricts this upstream
        try:
            new_image = record["dynamodb"].get("NewImage", {})
            pattern = _deserialize_stream_image(new_image)
            fired = _process_pattern_record(pattern)
            signals_fired.extend(fired)
            processed += 1
        except Exception as e:  # noqa: BLE001 - isolate bad records, don't fail the batch
            errors.append(str(e))
            print(f"Error processing pattern record: {e}")

    result = {"processed": processed, "signals_fired": signals_fired, "errors": errors}
    print(result)
    return result
