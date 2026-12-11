"""Explicit schema 4.0: supplied FX, exact exposure aggregation and cap checks.

This additive interface consumes positive position market values, not tax lots.
The v1/v2/v3 calculation modules and their responses remain unchanged.
"""
from __future__ import annotations

from datetime import datetime
from fractions import Fraction
import json
import re
import sys

from .contract import ContractError

SCHEMA_VERSION = "4.0"
COMPONENT_VERSION = "0.4.0"
MAX_INPUT_BYTES = 4_194_304
MAX_ACCOUNTS = 1000
MAX_POSITIONS = 10_000
MAX_FX_RATES = 100
MAX_FX_AGE_SECONDS = 604800
DECIMAL = re.compile(r"(?:0|[1-9][0-9]{0,17})(?:\.[0-9]{1,8})?\Z", re.ASCII)
IDENTIFIER = re.compile(r"[A-Z0-9][A-Z0-9._:-]{0,63}\Z", re.ASCII)
CURRENCY = re.compile(r"[A-Z]{3}\Z", re.ASCII)
STAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z\Z", re.ASCII)
ASSET_CLASSES = frozenset(("equity", "technology_equity", "bond", "cash", "tbill", "other"))


def _fields(value, keys, label):
    if type(value) is not dict or set(value) != set(keys):
        raise ContractError(label + " must have exactly the documented fields.")


def _decimal(value, label, *, positive=False, cap=False):
    if type(value) is not str or len(value) > 27 or DECIMAL.fullmatch(value) is None:
        raise ContractError(label + " must be a nonnegative decimal string with at most18 integer and8 fractional digits.")
    number = Fraction(value)
    if (positive and number <= 0) or (cap and number > 1):
        raise ContractError(label + " is outside its supported range.")
    return number


def _identifier(value, label):
    if type(value) is not str or IDENTIFIER.fullmatch(value) is None:
        raise ContractError(label + " must be a1..64-character uppercase ASCII identifier.")
    return value


def _currency(value, label):
    if type(value) is not str or CURRENCY.fullmatch(value) is None:
        raise ContractError(label + " must be a three-letter uppercase currency identifier.")
    return value


def _time(value, label):
    if type(value) is not str or STAMP.fullmatch(value) is None:
        raise ContractError(label + " must be YYYY-MM-DDTHH:MM:SSZ.")
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError as exc:
        raise ContractError(label + " is not a valid UTC calendar time.") from exc


def _fx(request):
    base = _currency(request["base_currency"], "base_currency")
    moment, quoted = _time(request["as_of"], "as_of"), _time(request["fx_as_of"], "fx_as_of")
    maximum = request["max_fx_age_seconds"]
    if type(maximum) is not int or not 0 <= maximum <= MAX_FX_AGE_SECONDS:
        raise ContractError("max_fx_age_seconds must be an integer in0..604800.")
    age = int((moment - quoted).total_seconds())
    if age < 0 or age > maximum:
        raise ContractError("FX declaration is future-dated or older than the caller's permitted age.")
    raw = request["fx_rates"]
    if type(raw) is not dict or not 1 <= len(raw) <= MAX_FX_RATES:
        raise ContractError("fx_rates must contain1..100 direct rates.")
    rates = {_currency(code, "rate currency"): _decimal(rate, "FX rate", positive=True)
             for code, rate in raw.items()}
    if base not in rates or rates[base] != 1:
        raise ContractError("The base currency must have an explicit FX rate of1.")
    return base, rates, age


def _caps(raw, permitted, label, *, assets=False):
    if type(raw) is not dict or len(raw) > 1000:
        raise ContractError(label + " must be a bounded mapping.")
    result = {}
    for key, value in raw.items():
        if assets:
            if type(key) is not str or key not in ASSET_CLASSES:
                raise ContractError("Unsupported asset-class cap key.")
        else:
            _identifier(key, "sector cap key")
        if key not in permitted:
            raise ContractError(label + " names a group absent from the supplied positions.")
        result[key] = _decimal(value, label + " value", cap=True)
    return result


def _exposures(groups, total, caps, key_name):
    rows = []
    for key, value in sorted(groups.items()):
        limit = caps.get(key)
        excess = None if limit is None else max(Fraction(0), value - total * limit)
        rows.append({key_name: key, "market_value_base": str(value), "weight": str(value / total),
                     "max_weight": None if limit is None else str(limit),
                     "limit_evaluated": limit is not None,
                     "breached": None if limit is None else excess > 0,
                     "excess_value_at_constant_total": None if excess is None else str(excess)})
    return rows


def analyze_v4(request):
    """Compute supplied exposure data exactly; no feed, I/O or trade execution."""
    _fields(request, {"schema_version", "as_of", "base_currency", "fx_as_of", "max_fx_age_seconds",
                      "fx_rates", "accounts", "max_non_cash_weight", "sector_caps", "asset_class_caps"}, "request")
    if request["schema_version"] != SCHEMA_VERSION:
        raise ContractError("Unsupported schema_version; expected string4.0.")
    base, rates, age = _fx(request)
    ticker_cap = _decimal(request["max_non_cash_weight"], "max_non_cash_weight", cap=True)
    accounts = request["accounts"]
    if type(accounts) is not list or not 1 <= len(accounts) <= MAX_ACCOUNTS:
        raise ContractError("accounts must contain1..1000 accounts.")
    account_rows, positions = [], []
    account_ids, definitions = set(), {}
    tickers, sectors, classes, currencies = {}, {}, {}, {}
    total = cash = Fraction(0)
    position_count = 0
    for account in accounts:
        _fields(account, {"account_id", "positions"}, "account")
        account_id = _identifier(account["account_id"], "account_id")
        if account_id in account_ids:
            raise ContractError("Duplicate account_id.")
        account_ids.add(account_id)
        raw_positions = account["positions"]
        if type(raw_positions) is not list or not raw_positions:
            raise ContractError("Each account requires positions.")
        position_count += len(raw_positions)
        if position_count > MAX_POSITIONS:
            raise ContractError("Household exceeds10000 positions.")
        account_value = Fraction(0)
        seen = set()
        for position in raw_positions:
            _fields(position, {"position_id", "ticker", "currency", "market_value", "sector", "asset_class"}, "position")
            position_id = _identifier(position["position_id"], "position_id")
            if position_id in seen:
                raise ContractError("Duplicate position_id within an account.")
            seen.add(position_id)
            ticker = _identifier(position["ticker"], "ticker")
            currency = _currency(position["currency"], "position currency")
            if currency not in rates:
                raise ContractError("Missing an explicit FX rate for a position currency.")
            sector = _identifier(position["sector"], "sector")
            asset = position["asset_class"]
            if type(asset) is not str or asset not in ASSET_CLASSES:
                raise ContractError("Unsupported asset_class.")
            if (asset == "cash") != (sector == "CASH"):
                raise ContractError("Cash uses sector CASH; non-cash positions cannot use sector CASH.")
            identity = (sector, asset)
            if ticker in definitions and definitions[ticker] != identity:
                raise ContractError("Each ticker requires consistent sector and asset_class declarations.")
            definitions[ticker] = identity
            local_value = _decimal(position["market_value"], "market_value", positive=True)
            value = local_value * rates[currency]
            account_value += value
            total += value
            tickers[ticker] = tickers.get(ticker, Fraction(0)) + value
            sectors[sector] = sectors.get(sector, Fraction(0)) + value
            classes[asset] = classes.get(asset, Fraction(0)) + value
            currencies[currency] = currencies.get(currency, Fraction(0)) + value
            if asset == "cash":
                cash += value
            positions.append({"account_id": account_id, "position_id": position_id, "ticker": ticker,
                              "currency": currency, "market_value_local": str(local_value),
                              "fx_to_base": str(rates[currency]), "market_value_base": str(value),
                              "sector": sector, "asset_class": asset})
        account_rows.append({"account_id": account_id, "position_count": len(raw_positions),
                             "market_value_base": str(account_value)})
    sector_caps = _caps(request["sector_caps"], sectors, "sector_caps")
    asset_caps = _caps(request["asset_class_caps"], classes, "asset_class_caps", assets=True)
    ticker_caps = {key: ticker_cap for key in tickers if definitions[key][1] != "cash"}
    ticker_rows = _exposures(tickers, total, ticker_caps, "ticker")
    for row in ticker_rows:
        row.update(sector=definitions[row["ticker"]][0], asset_class=definitions[row["ticker"]][1])
    values = [value for key, value in tickers.items() if definitions[key][1] != "cash"]
    if cash:
        values.append(cash)
    squares = sum((value * value for value in values), Fraction(0))
    sector_rows = _exposures(sectors, total, sector_caps, "sector")
    asset_rows = _exposures(classes, total, asset_caps, "asset_class")
    return {"schema_version": SCHEMA_VERSION, "component_version": COMPONENT_VERSION,
            "arithmetic": "exact_decimal_input_rational_output", "as_of": request["as_of"],
            "base_currency": base, "fx_as_of": request["fx_as_of"], "fx_age_seconds": age,
            "fx_quote_convention": "base_currency_units_per_one_source_currency_unit",
            "fx_rates": {key: str(value) for key, value in sorted(rates.items())},
            "household": {"account_count": len(accounts), "position_count": position_count,
                          "total_market_value_base": str(total), "cash_value_base": str(cash),
                          "accounts": sorted(account_rows, key=lambda row: row["account_id"]),
                          "positions": sorted(positions, key=lambda row: (row["account_id"], row["position_id"])),
                          "ticker_exposures": ticker_rows, "sector_exposures": sector_rows,
                          "asset_class_exposures": asset_rows,
                          "currency_exposures": [{"currency": key, "market_value_base": str(value),
                                                   "weight": str(value / total)} for key, value in sorted(currencies.items())],
                          "concentration": {"hhi": str(squares / (total * total)),
                                            "effective_positions": str(total * total / squares),
                                            "cash_method": "all_cash_tickers_one_bucket"}},
            "limits": {"any_evaluated_limit_breached": any(row["breached"] is True for row in ticker_rows + sector_rows + asset_rows),
                       "uncapped_sectors": sorted(set(sectors) - set(sector_caps)),
                       "uncapped_asset_classes": sorted(set(classes) - set(asset_caps)),
                       "calculation": "max(0, group_value - max_weight * unchanged_household_total)",
                       "scope": "independent_axis_excesses_not_additive_or_a_joint_trade_plan"},
            "limitations": [
                "Values, ticker identities, sector/class labels, FX rates and timestamps are caller declarations; no market data is fetched or verified.",
                "Currency identifiers have syntax validation only; no currency registry, FX liquidity or executable conversion is asserted.",
                "Positive gross position values only; no shorting, leverage, derivative look-through, tax-lot simulation or trade execution in schema4.0.",
                "Each cap excess assumes unchanged total and reallocation outside that group. Overlapping ticker/sector/class excesses must not be summed.",
                "No jointly feasible remediation, global optimum, credit quality, tax or regulatory conclusion is supplied.",
                "Uncapped groups are explicitly identified; no compliance conclusion is made for them.",
            ]}


def main():
    from .__main__ import _constant, _object
    try:
        raw = sys.stdin.buffer.read(MAX_INPUT_BYTES + 1)
        if len(raw) > MAX_INPUT_BYTES:
            raise ContractError("Request exceeds4194304 bytes.")
        request = json.loads(raw.decode("utf-8"), object_pairs_hook=_object, parse_constant=_constant)
        print(json.dumps({"status": "OK", "result": analyze_v4(request)}, allow_nan=False, sort_keys=True))
        return 0
    except (ValueError, UnicodeError, RecursionError, OverflowError) as exc:
        print(json.dumps({"status": "INVALID_INPUT", "error": str(exc)[:250]}, allow_nan=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
