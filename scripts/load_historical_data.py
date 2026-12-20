#!/usr/bin/env python3
"""
PAPER TRADING ONLY. Not financial advice.
Trading involves risk of loss.

scripts/load_historical_data.py
------------------------------------
One-time (or periodic) backfill script: fetches up to 2 years of 1-minute
OHLCV history per symbol from Twelve Data and writes it to S3 as Parquet,
partitioned by symbol and date, for the backtest Athena/Glue pipeline.

    s3://<HistoricalDataBucket>/ohlcv/symbol=AAPL/date=2024-01-15/data.parquet

Run this manually before the first backtest, and periodically afterward
to keep historical coverage current. NOT triggered automatically by any
Lambda/schedule in this layer - operator-run only.

USAGE:
    python scripts/load_historical_data.py \
        --bucket stock-agent-dev-historical-v2-123456789012 \
        --secret-arn arn:aws:secretsmanager:...:secret:stock-agent/twelvedata \
        --region us-east-1

SECURITY NOTE: the Twelve Data API key is read from Secrets Manager only
(never from an environment variable or a --api-key CLI argument, which
would be visible in shell history / process listings). This mirrors
lambdas/fetcher/handler.py's approach exactly.
"""

import argparse
import io
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

import boto3

try:
    import pandas as pd
    import pyarrow  # noqa: F401 - imported to fail fast if missing, used via pandas' to_parquet
except ImportError:
    print("This script requires pandas and pyarrow: pip install pandas pyarrow", file=sys.stderr)
    raise

TWELVE_DATA_BASE_URL = "https://api.twelvedata.com/time_series"
REQUEST_TIMEOUT_SECONDS = 15
RATE_LIMIT_SLEEP_SECONDS = 8  # conservative gap between calls - tune to your plan's rate limit

# Mirrors lambdas/fetcher/config.py SYMBOLS - display symbol only here
# (the script maps to Twelve Data's own symbol format internally).
SYMBOL_MAP = {
    "AAPL": "AAPL",
    "RELIANCE": "RELIANCE:NSE",
    "VOD": "VOD:LSE",  # UNVERIFIED exchange code - see lambdas/fetcher/config.py note
    "7203": "7203:TSE",  # UNVERIFIED exchange code - see lambdas/fetcher/config.py note
    "BHP": "BHP:ASX",  # UNVERIFIED exchange code - see lambdas/fetcher/config.py note
    "ASML": "ASML:EURONEXT",  # UNVERIFIED exchange code - see lambdas/fetcher/config.py note
}


def _get_api_key(secret_arn: str, region: str) -> str:
    client = boto3.client("secretsmanager", region_name=region)
    resp = client.get_secret_value(SecretId=secret_arn)
    secret = resp["SecretString"]
    try:
        parsed = json.loads(secret)
        return parsed.get("api_key", secret)
    except json.JSONDecodeError:
        return secret


def _redact(message: str, api_key: str) -> str:
    if api_key and api_key in message:
        return message.replace(api_key, "***REDACTED***")
    return message


def _fetch_time_series(td_symbol: str, api_key: str, start_date: str, end_date: str) -> list[dict]:
    """Fetches 1-minute OHLCV between start_date and end_date (inclusive).
    Twelve Data's time_series endpoint paginates internally for large
    ranges on most plans - this calls it once per (start,end) pair
    assuming the plan's own limits; if your plan truncates results,
    reduce the per-call window (see main()'s day-chunking loop)."""
    url = (
        f"{TWELVE_DATA_BASE_URL}?symbol={td_symbol}&interval=1min"
        f"&start_date={start_date}&end_date={end_date}&apikey={api_key}&format=JSON&outputsize=5000"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "stock-agent-historical-loader/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT_SECONDS) as resp:
            body = resp.read().decode("utf-8")
            data = json.loads(body)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code} fetching {td_symbol}") from e
    except urllib.error.URLError as e:
        raise RuntimeError(_redact(str(e.reason), api_key)) from e

    if data.get("status") == "error":
        raise RuntimeError(_redact(data.get("message", "unknown Twelve Data error"), api_key))

    values = data.get("values", [])
    rows = []
    for v in values:
        dt = datetime.strptime(v["datetime"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        rows.append(
            {
                "timestamp": int(dt.timestamp() * 1000),
                "open": float(v["open"]),
                "high": float(v["high"]),
                "low": float(v["low"]),
                "close": float(v["close"]),
                "volume": int(float(v.get("volume", 0) or 0)),
                "date": dt.strftime("%Y-%m-%d"),
            }
        )
    return rows


def _partition_exists(s3_client, bucket: str, symbol: str, date_str: str) -> bool:
    key = f"ohlcv/symbol={symbol}/date={date_str}/data.parquet"
    try:
        s3_client.head_object(Bucket=bucket, Key=key)
        return True
    except s3_client.exceptions.ClientError:
        return False


def _write_parquet_partition(s3_client, bucket: str, symbol: str, date_str: str, rows: list[dict]):
    df = pd.DataFrame(rows)[["timestamp", "open", "high", "low", "close", "volume"]]
    buffer = io.BytesIO()
    df.to_parquet(buffer, engine="pyarrow", index=False)
    buffer.seek(0)
    key = f"ohlcv/symbol={symbol}/date={date_str}/data.parquet"
    s3_client.put_object(Bucket=bucket, Key=key, Body=buffer.getvalue())
    print(f"  wrote {len(rows)} rows -> s3://{bucket}/{key}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bucket", required=True, help="HistoricalDataBucket (v2) name")
    parser.add_argument("--secret-arn", required=True, help="Secrets Manager ARN holding the Twelve Data API key")
    parser.add_argument("--region", default="us-east-1")
    parser.add_argument("--days-back", type=int, default=730, help="How many days of history to backfill (max 2 years)")
    parser.add_argument("--symbols", nargs="*", default=list(SYMBOL_MAP.keys()), help="Subset of symbols to load")
    args = parser.parse_args()

    if args.days_back > 730:
        print("ERROR: --days-back cannot exceed 730 (2 years)", file=sys.stderr)
        sys.exit(1)

    api_key = _get_api_key(args.secret_arn, args.region)
    s3_client = boto3.client("s3", region_name=args.region)

    end = datetime.now(timezone.utc).date()
    start = end - timedelta(days=args.days_back)

    for symbol in args.symbols:
        if symbol not in SYMBOL_MAP:
            print(f"WARNING: unknown symbol '{symbol}', skipping", file=sys.stderr)
            continue
        td_symbol = SYMBOL_MAP[symbol]
        print(f"Loading {symbol} ({td_symbol}) from {start} to {end}...")

        # Chunk by week to stay within typical outputsize/rate limits -
        # 1-minute candles over a week is ~2,500 rows for a 5-day market.
        chunk_start = start
        while chunk_start <= end:
            chunk_end = min(chunk_start + timedelta(days=6), end)
            start_str = chunk_start.strftime("%Y-%m-%d")
            end_str = chunk_end.strftime("%Y-%m-%d")

            try:
                rows = _fetch_time_series(td_symbol, api_key, start_str, end_str)
            except RuntimeError as e:
                print(f"  ERROR fetching {symbol} {start_str}..{end_str}: {e}", file=sys.stderr)
                chunk_start = chunk_end + timedelta(days=1)
                time.sleep(RATE_LIMIT_SLEEP_SECONDS)
                continue

            # Group fetched rows by date, write one Parquet partition per date
            by_date: dict[str, list[dict]] = {}
            for row in rows:
                by_date.setdefault(row["date"], []).append(row)

            for date_str, date_rows in by_date.items():
                if _partition_exists(s3_client, args.bucket, symbol, date_str):
                    print(f"  skip {symbol} {date_str} (already in S3)")
                    continue
                _write_parquet_partition(s3_client, args.bucket, symbol, date_str, date_rows)

            chunk_start = chunk_end + timedelta(days=1)
            time.sleep(RATE_LIMIT_SLEEP_SECONDS)

    print("Done. Run a Glue Crawler (or MSCK REPAIR TABLE via Athena) to register new partitions before backtesting.")


if __name__ == "__main__":
    main()
