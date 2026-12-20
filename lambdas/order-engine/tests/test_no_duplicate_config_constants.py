"""
PAPER TRADING ONLY. Not financial advice.
Trading involves risk of loss.

lambdas/order-engine/tests/test_no_duplicate_config_constants.py
----------------------------------------------------------------------
Fails the build if UNLIMITED_LIVE_ACKNOWLEDGED (or any other constant
that is supposed to live ONLY in trading_core.safety) is re-defined in
any Lambda-local config.py. This is the regression test requested
after the post-Layer-8 review found UNLIMITED_LIVE_ACKNOWLEDGED
duplicated in lambdas/order-engine/config.py AND
lambdas/live-mode/config.py with no mechanism catching drift between
the two copies.

This test does NOT require pytest or any package beyond stdlib - it
parses each config.py file as Python source (ast.parse) and checks for
a module-level assignment to any name in SHARED_ONLY_CONSTANTS, rather
than importing the modules (which would require each Lambda's own
environment variables to be set, unrelated to what this test checks).

Run with: python -m pytest lambdas/order-engine/tests/test_no_duplicate_config_constants.py
or directly: python lambdas/order-engine/tests/test_no_duplicate_config_constants.py
"""

import ast
import glob
import os

# Names that must be defined ONLY in layers/trading-core/python/trading_core/safety.py -
# never re-declared as a module-level assignment in any lambdas/*/config.py.
SHARED_ONLY_CONSTANTS = {"UNLIMITED_LIVE_ACKNOWLEDGED"}

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))


def _find_module_level_assignments(file_path: str) -> set:
    """Returns the set of names assigned at module (top) level in the
    given Python file, via ast - does not execute the file."""
    with open(file_path) as f:
        source = f.read()
    tree = ast.parse(source, filename=file_path)
    names = set()
    for node in tree.body:  # module-level statements only, not nested
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    names.add(target.id)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
    return names


def test_no_duplicate_shared_constants_in_lambda_configs():
    """Every lambdas/*/config.py must NOT define any name in
    SHARED_ONLY_CONSTANTS - those names must come from
    trading_core.safety only."""
    config_files = glob.glob(os.path.join(REPO_ROOT, "lambdas", "*", "config.py"))
    assert config_files, "No lambdas/*/config.py files found - check REPO_ROOT resolution before trusting a pass here"

    violations = []
    for path in config_files:
        assigned_names = _find_module_level_assignments(path)
        duplicated = assigned_names & SHARED_ONLY_CONSTANTS
        if duplicated:
            violations.append((path, duplicated))

    assert not violations, (
        "The following config.py files re-define constants that must live ONLY in "
        f"trading_core.safety: {violations}"
    )


def test_shared_constant_exists_in_trading_core_safety():
    """Sanity check the other direction: trading_core.safety must
    actually define every name in SHARED_ONLY_CONSTANTS - a passing
    test_no_duplicate_... above is worthless if the constant doesn't
    exist anywhere at all."""
    safety_path = os.path.join(REPO_ROOT, "layers", "trading-core", "python", "trading_core", "safety.py")
    assert os.path.exists(safety_path), f"trading_core/safety.py not found at {safety_path}"

    assigned_names = _find_module_level_assignments(safety_path)
    missing = SHARED_ONLY_CONSTANTS - assigned_names
    assert not missing, f"trading_core/safety.py is missing expected constant(s): {missing}"


if __name__ == "__main__":
    test_no_duplicate_shared_constants_in_lambda_configs()
    print("PASS: no lambdas/*/config.py duplicates a shared-only constant")
    test_shared_constant_exists_in_trading_core_safety()
    print("PASS: trading_core/safety.py defines all expected shared constants")
