#!/usr/bin/env python3
"""Repeated exact-household benchmark, with separate aggregation and plan timing.

Default: 10,000 account/ticker positions in 50 accounts, 200 household tickers.
The <100 ms target applies to validation+aggregation, not the richer plan/CLI.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
from fractions import Fraction
import gc
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import time
import tracemalloc

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from prl_risk_component import __version__, aggregate_household_holdings, analyze_v3


def fixture(positions=10_000, accounts=50):
    per_account = positions // accounts
    cap_units = 100_000_000 // (2 * per_account)
    cap = f"{cap_units // 100_000_000}.{cap_units % 100_000_000:08d}".rstrip("0").rstrip(".")
    categories = ("taxable", "tax_deferred", "tax_exempt")
    rows = []
    for account in range(accounts):
        rows.append({"account_id": f"A{account:04}", "category": categories[account % 3], "lots": [
            {"lot_id": f"L{ticker:05}", "ticker": f"P{ticker:05}", "asset_class": "equity",
             "shares": "1", "price": "100", "cost_basis_per_share": str(50+(account+ticker) % 50),
             "holding_period": "long_term" if (account+ticker) % 2 else "short_term"}
            for ticker in range(per_account)]})
    return {"schema_version": "3.0", "accounts": rows, "max_non_cash_weight": cap}


def summary(values):
    ordered = sorted(values)
    return {"samples": values, "sample_count": len(values), "min": ordered[0],
            "median": statistics.median(values), "p95_nearest_rank": ordered[math.ceil(0.95*len(values))-1], "max": ordered[-1]}


def verify_household(result, positions, accounts):
    distinct = positions // accounts
    assert result["account_count"] == accounts and result["lot_count"] == positions
    assert result["ticker_count"] == distinct
    assert Fraction(result["total_market_value"]) == 100 * positions
    assert Fraction(result["concentration"]["hhi"]) == Fraction(1, distinct)
    assert Fraction(result["concentration"]["effective_positions"]) == distinct


def verify_full(result, positions, accounts, cap):
    verify_household(result["household"], positions, accounts)
    distinct, total = positions // accounts, 100 * positions
    cap = Fraction(cap)
    expected_sale = distinct * (100 * accounts - cap * total)
    plan = result["remediation"]
    assert Fraction(plan["minimum_sale_notional"]) == expected_sale
    assert sum(Fraction(trade["sell_notional"]) for trade in plan["trades"]) == expected_sale
    assert sum(Fraction(row["ending_cash_value"]) for row in plan["cash_by_account"]) == expected_sale
    assert Fraction(plan["post_trade_concentration"]["hhi"]) == (expected_sale / total)**2 + distinct*cap**2
    assert plan["cap_satisfied"] and plan["exact_value_conservation"]
    comparison = plan["comparison"]
    assert Fraction(comparison["hypothetical_gain_proxy_difference"]) == Fraction(comparison["pro_rata_taxable_category_gain_proxy"]) - Fraction(comparison["policy_taxable_category_gain_proxy"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--positions", type=int, default=10_000)
    parser.add_argument("--accounts", type=int, default=50)
    parser.add_argument("--repeats", type=int, default=25)
    parser.add_argument("--cli-repeats", type=int, default=5)
    parser.add_argument("--memory-repeats", type=int, default=3)
    args = parser.parse_args()
    if (not 1 <= args.accounts <= 1000 or not args.accounts <= args.positions <= 10_000
            or args.positions % args.accounts or not 2 <= args.repeats <= 1000
            or not 1 <= args.cli_repeats <= 100 or not 1 <= args.memory_repeats <= 100):
        parser.error("Use 1..1000 accounts and <=10000 positions divisible by accounts; repeats 2..1000, CLI/memory repeats 1..100.")
    data = fixture(args.positions, args.accounts)
    raw = json.dumps(data, separators=(",", ":"), allow_nan=False).encode()
    assert len(raw) <= 4_194_304
    cap = data["max_non_cash_weight"]
    warm = aggregate_household_holdings(data["accounts"], cap)
    verify_household(warm, args.positions, args.accounts)
    full = analyze_v3(data)
    verify_full(full, args.positions, args.accounts, cap)
    canonical = (json.dumps({"status": "OK", "result": full}, sort_keys=True, allow_nan=False)+"\n").encode()
    output_hash = hashlib.sha256(canonical).hexdigest()
    output_size, trade_count = len(canonical), len(full["remediation"]["trades"])
    del warm, full, canonical
    aggregation_ms, plan_ms = [], []
    for _ in range(args.repeats):
        gc.collect()
        start = time.perf_counter_ns()
        result = aggregate_household_holdings(data["accounts"], cap)
        aggregation_ms.append((time.perf_counter_ns()-start)/1_000_000)
        verify_household(result, args.positions, args.accounts)
        del result
        gc.collect()
        start = time.perf_counter_ns()
        result = analyze_v3(data)
        plan_ms.append((time.perf_counter_ns()-start)/1_000_000)
        verify_full(result, args.positions, args.accounts, cap)
        assert hashlib.sha256((json.dumps({"status": "OK", "result": result}, sort_keys=True, allow_nan=False)+"\n").encode()).hexdigest() == output_hash
        del result
    cli_ms = []
    for _ in range(args.cli_repeats):
        start = time.perf_counter_ns()
        p = subprocess.run([sys.executable, "-m", "prl_risk_component.v3"], cwd=ROOT, input=raw, capture_output=True, timeout=60)
        cli_ms.append((time.perf_counter_ns()-start)/1_000_000)
        assert p.returncode == 0 and p.stderr == b"", (p.returncode, p.stderr)
        assert hashlib.sha256(p.stdout).hexdigest() == output_hash
    del p
    peaks = []
    for _ in range(args.memory_repeats):
        gc.collect()
        tracemalloc.start()
        parsed = json.loads(raw)
        result = analyze_v3(parsed)
        encoded = json.dumps({"status": "OK", "result": result}, sort_keys=True, allow_nan=False).encode()
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        peaks.append(peak)
        verify_full(result, args.positions, args.accounts, cap)
        del parsed, result, encoded
    paths = [*sorted((ROOT/"prl_risk_component").glob("*.py")), ROOT/"pyproject.toml", Path(__file__).resolve()]
    receipt = {
        "kind": "local_synthetic_measurement_not_sla_or_tax_savings_evidence",
        "measured_at_utc": datetime.now(timezone.utc).isoformat(), "distribution_version": __version__,
        "schema_version": "3.0", "account_positions": args.positions, "accounts": args.accounts,
        "distinct_household_tickers": args.positions // args.accounts, "trade_records": trade_count,
        "input_bytes": len(raw), "output_bytes": output_size, "output_sha256": output_hash,
        "aggregation_latency_ms": summary(aggregation_ms), "complete_plan_latency_ms": summary(plan_ms),
        "cli_latency_ms": summary(cli_ms), "python_traced_peak_bytes": summary(peaks),
        "aggregation_median_target_ms": 100, "observed_aggregation_median_under_target": statistics.median(aggregation_ms) < 100,
        "correctness": "exact_independent_equal_weight_sale_value_cash_and_gain_difference_oracles_passed",
        "environment": {"python": platform.python_version(), "implementation": platform.python_implementation(),
                        "platform": platform.platform(), "machine": platform.machine(), "logical_cpus": os.cpu_count()},
        "source_sha256": {str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths},
        "scope": [
            "Aggregation includes input validation, normalization, grouping, account/household concentration and cap-breach output.",
            "Complete plan includes validation, aggregation, exact lot allocation, gain comparison and account cash outputs.",
            "API samples exclude import, JSON parsing and serialization; CLI samples include fresh process, JSON and local pipes.",
            "Memory samples include parse/complete-plan/encode Python allocations; exclude raw input bytes and interpreter/RSS overhead.",
            "Shared execution host, one synthetic workload and no Windows execution; no performance guarantee or buyer-time-savings claim.",
        ],
    }
    print(json.dumps(receipt, sort_keys=True, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
