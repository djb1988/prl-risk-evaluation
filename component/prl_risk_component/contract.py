"""Versioned dependency-free input/output boundary around the inspected core.

All values are in a single caller-supplied valuation unit. Inputs are positive
positions, not short positions, derivatives, liabilities or FX conversions.
"""
from __future__ import annotations
import math
import re
from ._core import SCENARIOS, concentration, normalize_holdings, scenario_position_shocks

SCHEMA_VERSION = "1.0"
COMPONENT_VERSION = "0.1.1"
MAX_POSITIONS = 10_000
TICKER = re.compile(r"[A-Z0-9][A-Z0-9._:-]{0,31}\Z")


class ContractError(ValueError):
    """The request does not meet the explicit component contract."""


def _number(value, name, *, positive=False, lower=None, upper=None):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ContractError(f"{name} must be a JSON number, not a boolean or numeric string.")
    try:
        result = float(value)
    except (ValueError, TypeError, OverflowError) as exc:
        raise ContractError(f"{name} is outside the finite numeric range.") from exc
    if not math.isfinite(result):
        raise ContractError(f"{name} must be finite.")
    if positive and result <= 0:
        raise ContractError(f"{name} must be positive.")
    if lower is not None and result < lower or upper is not None and result > upper:
        raise ContractError(f"{name} is outside the supported range.")
    return result


def _keys(value, required, optional, name):
    if not isinstance(value, dict):
        raise ContractError(f"{name} must be an object.")
    if not required <= value.keys() or value.keys() - required - optional:
        raise ContractError(f"{name} has missing or unsupported fields.")


def _finite_tree(value):
    if isinstance(value, float) and not math.isfinite(value):
        raise ContractError("Calculated output exceeds the finite numeric range.")
    if isinstance(value, dict):
        for child in value.values():
            _finite_tree(child)
    elif isinstance(value, list):
        for child in value:
            _finite_tree(child)


def analyze(request):
    """Return a deterministic schema-1.0 result without network or file writes."""
    _keys(request, {"schema_version", "holdings", "scenario"}, set(), "request")
    if request["schema_version"] != SCHEMA_VERSION:
        raise ContractError("Unsupported schema_version; expected string 1.0.")
    holdings = request["holdings"]
    if not isinstance(holdings, list) or not 1 <= len(holdings) <= MAX_POSITIONS:
        raise ContractError("holdings must contain 1 through 10000 positions.")
    rows, seen = [], set()
    for index, row in enumerate(holdings, 1):
        _keys(row, {"ticker", "shares", "price"}, {"sector"}, f"holding {index}")
        raw_ticker = row["ticker"]
        if not isinstance(raw_ticker, str):
            raise ContractError(f"holding {index} ticker must be a string.")
        ticker = raw_ticker.strip().upper()
        if not TICKER.fullmatch(ticker):
            raise ContractError(f"holding {index} ticker has unsupported characters or length.")
        if ticker in seen:
            raise ContractError("Duplicate normalized ticker; aggregate lots before submission.")
        seen.add(ticker)
        shares = _number(row["shares"], f"holding {index} shares", positive=True)
        price = _number(row["price"], f"holding {index} price", positive=True)
        value = shares * price
        if not math.isfinite(value) or value <= 0:
            raise ContractError(f"holding {index} market value overflows or underflows.")
        sector = row.get("sector", "Unclassified")
        if not isinstance(sector, str) or not 1 <= len(sector.strip()) <= 100:
            raise ContractError(f"holding {index} sector must be a nonempty string up to 100 characters.")
        rows.append({"Ticker": ticker, "Shares": shares, "Price": price, "Sector": sector.strip()})
    scenario = request["scenario"]
    _keys(scenario, {"name", "shock"}, set(), "scenario")
    name = scenario["name"]
    if not isinstance(name, str) or name not in SCENARIOS:
        raise ContractError("Unsupported scenario name.")
    shock = _number(scenario["shock"], "scenario shock", lower=-1, upper=1)
    try:
        clean = normalize_holdings(rows)
        total = sum(row["Market Value"] for row in clean)
        shocks = scenario_position_shocks([r["Sector"] for r in clean], name, shock)
        positions = []
        for row, applied in zip(clean, shocks):
            value = row["Market Value"]
            pnl = value * applied
            # For losses of at least half the position, the remaining fraction
            # is exactly representable; subtracting rounded P&L loses precision.
            stressed_value = value * (1.0 + applied) if applied <= -0.5 else value + pnl
            positions.append({
                "ticker": row["Ticker"], "sector": row["Sector"],
                "shares": row["Shares"], "price": row["Price"],
                "market_value": value, "weight": row["Weight"],
                "applied_shock": applied, "pnl": pnl, "stressed_value": stressed_value,
            })
        pnl = sum(p["pnl"] for p in positions)
        result = {
            "schema_version": SCHEMA_VERSION,
            "component_version": COMPONENT_VERSION,
            "method": "positive_holdings_hhi_and_deterministic_sensitivity",
            "position_count": len(clean),
            "total_market_value": total,
            "concentration_hhi": concentration([r["Weight"] for r in clean]),
            "scenario": {"name": name, "requested_shock": shock, "total_pnl": pnl,
                         "portfolio_return": pnl / total, "stressed_total": math.fsum(p["stressed_value"] for p in positions)},
            "positions": positions,
            "limitations": [
                "Single caller-supplied valuation unit; no currency conversion.",
                "No short positions, derivatives, leverage, historical probability, or forecast.",
                "Technology and rates mappings are fixed sector-string heuristics.",
                "No market-data, custody, tenant isolation, or live trading integration.",
            ],
        }
        _finite_tree(result)
        return result
    except (ValueError, TypeError, OverflowError) as exc:
        if isinstance(exc, ContractError):
            raise
        raise ContractError(str(exc)) from exc
