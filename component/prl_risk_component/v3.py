"""Explicit schema-3.0 household/lot simulation API and bounded JSON CLI."""
from __future__ import annotations

import json
import sys

from .contract import ContractError, _keys
from .household import _aggregate, _decimal, _prepare, _remediate

SCHEMA_VERSION = "3.0"
COMPONENT_VERSION = "0.3.0"
MAX_INPUT_BYTES = 4_194_304


def analyze_v3(request):
    _keys(request, {"schema_version", "accounts", "max_non_cash_weight"}, set(), "request")
    if request["schema_version"] != SCHEMA_VERSION:
        raise ContractError("Unsupported schema_version; expected string 3.0.")
    cap = _decimal(request["max_non_cash_weight"], "max_non_cash_weight", cap=True)
    portfolio = _prepare(request["accounts"])
    return {
        "schema_version": SCHEMA_VERSION, "component_version": COMPONENT_VERSION,
        "arithmetic": "exact_decimal_input_rational_output",
        "household": _aggregate(portfolio, cap), "remediation": _remediate(portfolio, cap),
        "limitations": [
            "Hypothetical gain-comparison simulation, not tax advice, tax optimization, a tax bill or guaranteed tax savings.",
            "Account categories and holding periods are caller declarations, not verified legal classifications.",
            "Priority account gains are reported economically; exclusion from the taxable-category proxy does not assert zero actual tax.",
            "No withdrawal, distribution, transfer, exemption, contribution or account-eligibility conclusion is made.",
            "Wash-sale, related-party, household attribution, jurisdiction, tax rates, loss limits, fees and trading constraints are excluded.",
            "Single caller valuation unit and one price/class per ticker; no FX, derivatives, shorts, leverage or market-data retrieval.",
            "Fractional fixed-price sales; proceeds stay in the source account only in this model; no executable orders.",
            "Minimum notional meets the non-cash ticker cap only; declared lot priority is not a global gain/tax optimizer.",
            "All cash aggregates to one concentration bucket; HHI can increase after cap remediation; effective positions are not independent bets.",
            "A household ticker weight is an account-value-weighted average; it cannot exceed the largest corresponding account weight.",
            "Numeric output strings are exact reduced rationals; aggregate rational numerator/denominator complexity is bounded to 8192 bits.",
        ],
    }


def main():
    from .__main__ import _constant, _object
    try:
        raw = sys.stdin.buffer.read(MAX_INPUT_BYTES + 1)
        if len(raw) > MAX_INPUT_BYTES:
            raise ContractError("Request exceeds 4194304 bytes.")
        request = json.loads(raw.decode("utf-8"), object_pairs_hook=_object, parse_constant=_constant)
        result = analyze_v3(request)
        print(json.dumps({"status": "OK", "result": result}, allow_nan=False, sort_keys=True))
        return 0
    except (ValueError, UnicodeDecodeError, RecursionError, OverflowError) as exc:
        print(json.dumps({"status": "INVALID_INPUT", "error": str(exc)[:250]}, allow_nan=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
