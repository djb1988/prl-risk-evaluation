"""Explicit opt-in schema 2.0 API/CLI. The default v1 CLI stays frozen."""
from __future__ import annotations

import json
import math
import sys

from .concentration import apply_limits, checked_sum, measure, validate_limits
from .contract import ContractError, MAX_POSITIONS, _finite_tree, _keys, _number
from .rebalance import minimum_sales_to_cash
from .stress import ASSET_CLASSES, normalized_ticker, resolve_stress

SCHEMA_VERSION = "2.0"
COMPONENT_VERSION = "0.2.0"


def _holdings(value):
    if not isinstance(value, list) or not 1 <= len(value) <= MAX_POSITIONS:
        raise ContractError("holdings must contain 1 through 10000 positions.")
    rows, seen = [], set()
    for index, row in enumerate(value, 1):
        _keys(row, {"ticker", "shares", "price", "asset_class"}, {"sector"}, f"holding {index}")
        ticker = normalized_ticker(row["ticker"], f"holding {index} ticker")
        if ticker in seen:
            raise ContractError("Duplicate normalized ticker; aggregate lots before submission.")
        seen.add(ticker)
        asset_class = row["asset_class"]
        if not isinstance(asset_class, str) or asset_class not in ASSET_CLASSES:
            raise ContractError("Unsupported explicit asset_class.")
        sector = row.get("sector", "Unclassified")
        if not isinstance(sector, str) or not 1 <= len(sector.strip()) <= 100:
            raise ContractError("sector must be a nonempty string up to 100 characters.")
        shares = _number(row["shares"], "shares", positive=True)
        price = _number(row["price"], "price", positive=True)
        market_value = shares * price
        if not math.isfinite(market_value) or market_value <= 0:
            raise ContractError("Market value overflows or underflows.")
        rows.append({"ticker": ticker, "shares": shares, "price": price,
                     "sector": sector.strip(), "asset_class": asset_class, "market_value": market_value})
    return sorted(rows, key=lambda row: row["ticker"])


def analyze_v2(request):
    """Analyze a strict schema-2.0 request; no I/O and no input mutation."""
    _keys(request, {"schema_version", "holdings", "stress"}, {"limits", "rebalance"}, "request")
    if request["schema_version"] != SCHEMA_VERSION:
        raise ContractError("Unsupported schema_version; expected string 2.0.")
    positions = _holdings(request["holdings"])
    total = checked_sum((row["market_value"] for row in positions), "Portfolio market value")
    # Explicit null is not an alternative spelling of an omitted object.
    limits = validate_limits(request["limits"]) if "limits" in request else None
    if "limits" in request and limits is None:
        raise ContractError("limits must be an object when supplied.")
    stress, shocks = resolve_stress(request["stress"], positions)
    for row in positions:
        value, shock = row["market_value"], shocks[row["ticker"]]
        pnl = value * shock
        # Preserve the v0.1.1 residual fix even after almost a complete wipe.
        stressed = value * (1.0 + shock) if shock <= -0.5 else value + pnl
        row.update(weight=value / total, applied_shock=shock, pnl=pnl, stressed_value=stressed)
    pnl = checked_sum((row["pnl"] for row in positions), "Stress P&L")
    stress.update(total_pnl=pnl, portfolio_return=pnl / total,
                  stressed_total=checked_sum((row["stressed_value"] for row in positions), "Stressed total"))
    metrics = apply_limits(measure((row["market_value"] for row in positions), total), limits)
    rebalance = minimum_sales_to_cash(positions, total, request["rebalance"], limits) if "rebalance" in request else None
    result = {
        "schema_version": SCHEMA_VERSION, "component_version": COMPONENT_VERSION,
        "method": "explicit_vector_stress_and_position_concentration",
        "position_count": len(positions), "total_market_value": total,
        "concentration": metrics, "stress": stress, "positions": positions,
        "rebalance": rebalance,
        "limitations": [
            "Illustrative sensitivity only: no historical calibration, loss probability, VaR/CVaR, or forecast.",
            "HHI and its reciprocal describe positions, not independent bets, correlation, or factor risk.",
            "Cash and T-bills have explicit assumed shocks; no asset is inferred to be risk-free.",
            "Single caller-supplied valuation unit; positive unlevered positions only; no FX conversion.",
            "Threshold alerts are caller-defined checks, not a regulatory compliance determination.",
            "No market-data, custody, tenant isolation, live trading integration, or investment recommendation.",
            "Binary64 arithmetic; P&L and surviving balances are rounded independently.",
        ],
    }
    _finite_tree(result)
    return result


def main():
    # Reuse the frozen adapter's byte limit and strict JSON parser hooks.
    from .__main__ import MAX_INPUT_BYTES, _constant, _object
    try:
        raw = sys.stdin.buffer.read(MAX_INPUT_BYTES + 1)
        if len(raw) > MAX_INPUT_BYTES:
            raise ContractError("Request exceeds 1048576 bytes.")
        request = json.loads(raw.decode("utf-8"), object_pairs_hook=_object, parse_constant=_constant)
        result = analyze_v2(request)
        sys.stdout.write(json.dumps({"status": "OK", "result": result}, allow_nan=False, sort_keys=True) + "\n")
        return 0
    except (ValueError, UnicodeDecodeError, RecursionError, OverflowError) as exc:
        sys.stdout.write(json.dumps({"status": "INVALID_INPUT", "error": str(exc)[:250]}, allow_nan=False) + "\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
