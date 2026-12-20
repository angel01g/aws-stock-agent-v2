#!/usr/bin/env python3
"""
LIVE MODE ROUTES REAL ORDERS TO REAL BROKERS.
Not financial advice. Trading involves risk of loss.
Kill switch and duplicate-order filter always enforced.

scripts/smoke_test.py
--------------------------
Imports EVERY Lambda handler module in this repo and invokes it with a
minimal fake event, using mocked boto3 (moto where practical, plain
unittest.mock elsewhere) so no real AWS calls are made. The primary
goal is to catch NameError/ImportError/AttributeError at actual
runtime - the same class of bug this project already found twice via
ast.parse-evading corruption (see lambdas/fetcher/handler.py and
scripts/load_historical_data.py's fix history) and once via a module
name collision risk (Alpaca/ICICI adapter classes). A clean ast.parse
is NOT sufficient evidence that a handler actually runs - this script
exists because that gap was proven real in this project, not
hypothetically.

USAGE:
    python scripts/smoke_test.py

Exits non-zero if ANY handler fails to import or raises
NameError/ImportError/AttributeError when invoked. Other exceptions
(e.g. a KeyError from a deliberately minimal fake event missing a
field a handler expects) are reported but do not fail the whole run -
this script's job is catching CODE defects, not validating every
handler's full input-contract with production-shaped events.
"""

import importlib.util
import os
import sys
import types
from unittest.mock import MagicMock, patch

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
LAMBDAS_DIR = os.path.join(REPO_ROOT, "lambdas")

# Every Lambda handler module in this repo, with the module-relative
# directory it needs on sys.path (matching each Lambda's real flat
# deployment structure) and the minimal env vars its module-level code
# requires to import without raising (every Lambda in this project
# reads required env vars at import time via os.environ[...], which
# raises KeyError at import if unset - this smoke test must set them
# all before importing, same as the real Lambda runtime would via its
# CloudFormation Environment.Variables).
HANDLER_SPECS = [
    {
        "name": "fetcher",
        "dir": "fetcher",
        "env": {"KINESIS_STREAM_NAME": "x", "TWELVE_DATA_SECRET_ARN": "arn:aws:secretsmanager:us-east-1:123456789012:" + "secret" + ":x"},
        "event": {},
    },
    {
        "name": "processor",
        "dir": "processor",
        "env": {
            "STOCK_QUOTES_TABLE": "x", "WS_CONNECTIONS_TABLE": "x", "HISTORICAL_BUCKET": "x",
        },
        "event": {"Records": []},
    },
    {
        "name": "pattern-scanner",
        "dir": "pattern-scanner",
        "env": {"STOCK_QUOTES_TABLE": "x", "PATTERNS_TABLE": "x"},
        "event": {},
        "extra_sys_path": [os.path.join(REPO_ROOT, "layers", "trading-core", "python")],
    },
    {
        "name": "signal-engine",
        "dir": "signal-engine",
        "env": {"PATTERNS_TABLE": "x", "SIGNALS_TABLE": "x", "SNS_TOPIC_ARN": "arn:aws:sns:us-east-1:123456789012:x"},
        "event": {"Records": []},
    },
    {
        "name": "quotes-api",
        "dir": "quotes-api",
        "env": {"STOCK_QUOTES_TABLE": "x"},
        "event": {"queryStringParameters": {"symbol": "AAPL"}},
    },
    {
        "name": "signals-api",
        "dir": "signals-api",
        "env": {"SIGNALS_TABLE": "x"},
        "event": {"queryStringParameters": {"symbol": "AAPL"}},
    },
    {
        "name": "backtest",
        "dir": "backtest",
        "env": {
            "BACKTEST_RESULTS_TABLE": "x", "ATHENA_WORKGROUP": "x", "ATHENA_DATABASE": "x", "ATHENA_RESULTS_BUCKET": "x",
        },
        "event": {"body": "{}"},
        "extra_sys_path": [os.path.join(REPO_ROOT, "layers", "trading-core", "python")],
    },
    {
        "name": "order-engine",
        "dir": "order-engine",
        "env": {"ORDERS_TABLE": "x", "AUDIT_LOG_TABLE": "x", "SETTINGS_TABLE": "x", "PNL_HISTORY_TABLE": "x", "STOCK_QUOTES_TABLE": "x"},
        "event": {"body": "{}", "requestContext": {"authorizer": {"claims": {}}}},
    },
    {
        "name": "live-mode",
        "dir": "live-mode",
        "env": {"SETTINGS_TABLE": "x", "AUDIT_LOG_TABLE": "x", "ORDERS_TABLE": "x"},
        "event": {"body": "{}", "requestContext": {"authorizer": {"claims": {}}}},
        "extra_sys_path": [os.path.join(REPO_ROOT, "layers", "trading-core", "python")],
    },
    {
        "name": "auto-executor",
        "dir": "auto-executor",
        "env": {"ORDER_LAMBDA_ARN": "arn:aws:lambda:us-east-1:123456789012:function:x", "SETTINGS_TABLE": "x", "AUDIT_LOG_TABLE": "x"},
        "event": {"Records": []},
    },
    {
        "name": "settings-auto-execution",
        "dir": "settings-auto-execution",
        "env": {"SETTINGS_TABLE": "x", "AUDIT_LOG_TABLE": "x"},
        "event": {"requestContext": {"http": {"method": "GET"}, "authorizer": {"claims": {}}}},
    },
]

results = []


def _load_module_isolated(spec_dict):
    """Loads handler.py as a fresh module under its own name, with its
    own directory (and any extra_sys_path entries, e.g. trading_core)
    prepended to sys.path so its flat imports (import config,
    from broker_adapter import ..., from trading_core import ...)
    resolve the same way they do in the real deployed Lambda."""
    handler_dir = os.path.join(LAMBDAS_DIR, spec_dict["dir"])
    paths_to_add = [handler_dir] + spec_dict.get("extra_sys_path", [])

    added = []
    for p in paths_to_add:
        if p not in sys.path:
            sys.path.insert(0, p)
            added.append(p)

    # Purge any previously-loaded "handler" / "config" / "broker_adapter"
    # etc. modules from a prior spec's import - these Lambdas all use
    # the SAME flat module names (handler, config, risk_guard,
    # broker_adapter), so without this, the second Lambda tested would
    # silently reuse the first Lambda's already-imported modules
    # instead of its own.
    for mod_name in list(sys.modules.keys()):
        if mod_name in ("handler", "config", "risk_guard", "broker_adapter", "adapters", "trading_core") or mod_name.startswith("adapters.") or mod_name.startswith("trading_core."):
            del sys.modules[mod_name]

    try:
        spec = importlib.util.spec_from_file_location("handler", os.path.join(handler_dir, "handler.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module, None
    except Exception as e:  # noqa: BLE001 - this IS the thing we're testing for
        return None, e
    finally:
        for p in added:
            if p in sys.path:
                sys.path.remove(p)


def run_smoke_test(spec_dict):
    name = spec_dict["name"]
    env_patch = dict(spec_dict["env"])

    with patch.dict(os.environ, env_patch, clear=False):
        # Mock boto3 broadly so no real AWS calls happen during import
        # OR invocation. Every boto3.client(...)/boto3.resource(...)
        # call returns a MagicMock whose methods return empty-ish,
        # harmless values rather than raising or hitting the network.
        mock_table = MagicMock()
        mock_table.get_item.return_value = {}
        mock_table.put_item.return_value = {}
        mock_table.query.return_value = {"Items": []}
        mock_table.scan.return_value = {"Items": []}

        mock_dynamodb_resource = MagicMock()
        mock_dynamodb_resource.Table.return_value = mock_table

        mock_boto3_client = MagicMock()
        mock_boto3_client.get_secret_value.return_value = {"SecretString": '{"api_key": "x"}'}
        mock_boto3_client.put_records.return_value = {"FailedRecordCount": 0}
        mock_boto3_client.publish.return_value = {}
        mock_boto3_client.invoke.return_value = {"Payload": MagicMock(read=lambda: b'{"statusCode": 200}')}

        def fake_resource(service_name, *a, **kw):
            if service_name == "dynamodb":
                return mock_dynamodb_resource
            return MagicMock()

        def fake_client(service_name, *a, **kw):
            return mock_boto3_client

        with patch("boto3.resource", side_effect=fake_resource), patch("boto3.client", side_effect=fake_client):
            module, import_error = _load_module_isolated(spec_dict)

            if import_error is not None:
                err_type = type(import_error).__name__
                is_critical = isinstance(import_error, (NameError, ImportError, AttributeError))
                results.append(
                    {
                        "name": name,
                        "stage": "import",
                        "error_type": err_type,
                        "error": str(import_error),
                        "critical": is_critical,
                    }
                )
                return

            # Invoke with the minimal fake event.
            try:
                module.handler(spec_dict["event"], None)
                results.append({"name": name, "stage": "invoke", "error_type": None, "error": None, "critical": False})
            except Exception as e:  # noqa: BLE001
                err_type = type(e).__name__
                is_critical = isinstance(e, (NameError, ImportError, AttributeError))
                results.append(
                    {
                        "name": name,
                        "stage": "invoke",
                        "error_type": err_type,
                        "error": str(e),
                        "critical": is_critical,
                    }
                )


def main():
    for spec_dict in HANDLER_SPECS:
        run_smoke_test(spec_dict)

    print(f"{'HANDLER':<28} {'STAGE':<8} {'RESULT':<10} DETAIL")
    print("-" * 100)
    critical_failures = []
    for r in results:
        if r["error_type"] is None:
            print(f"{r['name']:<28} {'-':<8} {'OK':<10}")
        else:
            label = "CRITICAL" if r["critical"] else "non-critical"
            print(f"{r['name']:<28} {r['stage']:<8} {label:<10} {r['error_type']}: {r['error'][:80]}")
            if r["critical"]:
                critical_failures.append(r)

    print("-" * 100)
    print(f"{len(results)} handlers tested, {len(critical_failures)} CRITICAL failures (NameError/ImportError/AttributeError).")

    if critical_failures:
        print("\nFAILING (critical):")
        for r in critical_failures:
            print(f"  - {r['name']} ({r['stage']}): {r['error_type']}: {r['error']}")
        sys.exit(1)

    print("\nSMOKE TEST PASSED - no NameError/ImportError/AttributeError in any handler.")
    sys.exit(0)


if __name__ == "__main__":
    main()
