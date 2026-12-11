"""Transparent illustrative sensitivity vectors; no historical calibration.

Asset classes are supplied by the caller. Tickers and sector strings never
determine asset class, and cash/T-bills have explicit nonzero preset shocks.
"""
from __future__ import annotations

from .contract import ContractError, TICKER, _keys, _number

ASSET_CLASSES = ("equity", "technology_equity", "bond", "cash", "tbill", "other")

# Tuples keep the built-in assumptions immutable. These are chosen examples,
# not estimates of any historical event or loss probability.
_PRESET_VECTORS = {
    "ILLUSTRATIVE_EQUITY_CREDIT": (-0.45, -0.45, -0.15, -0.01, -0.02, -0.30),
    "ILLUSTRATIVE_LIQUIDITY": (-0.34, -0.40, -0.12, -0.005, -0.01, -0.25),
    "ILLUSTRATIVE_RATE_DURATION": (-0.25, -0.33, -0.20, -0.005, -0.02, -0.15),
    "ILLUSTRATIVE_TECH_CONCENTRATION": (-0.15, -0.45, -0.05, -0.005, -0.01, -0.10),
}


def list_presets():
    """Return fresh copies of every preset and its complete class mapping."""
    return {name: dict(zip(ASSET_CLASSES, values)) for name, values in _PRESET_VECTORS.items()}


def normalized_ticker(value, label):
    if not isinstance(value, str):
        raise ContractError(f"{label} must be a string.")
    ticker = value.strip().upper()
    if not TICKER.fullmatch(ticker):
        raise ContractError(f"{label} has unsupported characters or length.")
    return ticker


def resolve_stress(request, positions):
    """Validate a complete vector and return metadata plus ticker shocks."""
    if not isinstance(request, dict):
        raise ContractError("stress must be an object.")
    mode = request.get("mode")
    if mode == "preset":
        _keys(request, {"mode", "name"}, set(), "stress")
        name = request["name"]
        if not isinstance(name, str) or name not in _PRESET_VECTORS:
            raise ContractError("Unsupported illustrative stress preset.")
        vector = dict(zip(ASSET_CLASSES, _PRESET_VECTORS[name]))
        metadata = {"mode": mode, "name": name, "calibration": "illustrative_not_historical",
                    "asset_class_shocks": vector}
        return metadata, {row["ticker"]: vector[row["asset_class"]] for row in positions}
    if mode == "custom":
        _keys(request, {"mode", "name", "shocks"}, set(), "stress")
        name = request["name"]
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 100:
            raise ContractError("Custom stress name must be a nonempty string up to 100 characters.")
        shocks = request["shocks"]
        if not isinstance(shocks, list) or len(shocks) != len(positions):
            raise ContractError("Custom shocks must cover every holding exactly once.")
        vector = {}
        for item in shocks:
            _keys(item, {"ticker", "shock"}, set(), "custom shock")
            ticker = normalized_ticker(item["ticker"], "custom shock ticker")
            if ticker in vector:
                raise ContractError("Duplicate normalized custom shock ticker.")
            vector[ticker] = _number(item["shock"], "custom shock", lower=-1, upper=1)
        if set(vector) != {row["ticker"] for row in positions}:
            raise ContractError("Custom shocks must cover every holding exactly once.")
        return {"mode": mode, "name": name.strip(), "calibration": "caller_supplied_not_verified",
                "coverage": "every_normalized_ticker"}, vector
    raise ContractError("stress mode must be preset or custom.")
