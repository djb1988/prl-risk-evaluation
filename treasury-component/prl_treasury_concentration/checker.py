"""Exact supplied corporate-treasury exposures against caller-defined limits.

No market feeds, deposit-insurance assumptions, credit assessment, netting,
regulatory thresholds or payment instructions are inferred by this module.
"""
from __future__ import annotations

from datetime import datetime
from fractions import Fraction
import re

SCHEMA_VERSION = "1.0"
COMPONENT_VERSION = "0.1.0"
MAX_INPUT_BYTES = 4_194_304
MAX_EXPOSURES = 10_000
MAX_COUNTERPARTIES = 1000
MAX_GROUPS = 1000
MAX_FX_RATES = 100
MAX_FX_AGE_SECONDS = 604800
DECIMAL = re.compile(r"(?:0|[1-9][0-9]{0,17})(?:\.[0-9]{1,8})?\Z", re.ASCII)
IDENTIFIER = re.compile(r"[A-Z0-9][A-Z0-9._:-]{0,63}\Z", re.ASCII)
CURRENCY = re.compile(r"[A-Z]{3}\Z", re.ASCII)
STAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z\Z", re.ASCII)
INSTRUMENT_TYPES = frozenset(("deposit", "money_market_fund", "treasury_security", "other"))


class TreasuryError(ValueError):
    """The supplied snapshot is outside the explicit treasury contract."""


def _fields(value, keys, label):
    if type(value) is not dict or set(value) != set(keys):
        raise TreasuryError(label + " must have exactly the documented fields.")


def _identifier(value, label):
    if type(value) is not str or IDENTIFIER.fullmatch(value) is None:
        raise TreasuryError(label + " must be a1..64-character uppercase ASCII identifier.")
    return value


def _currency(value, label):
    if type(value) is not str or CURRENCY.fullmatch(value) is None:
        raise TreasuryError(label + " must be a three-letter uppercase identifier.")
    return value


def _decimal(value, label, *, positive=False, cap=False):
    if type(value) is not str or len(value) > 27 or DECIMAL.fullmatch(value) is None:
        raise TreasuryError(label + " must be a plain nonnegative decimal string with at most18 integer and8 fractional digits.")
    number = Fraction(value)
    if (positive and number <= 0) or (cap and number > 1):
        raise TreasuryError(label + " is outside its supported range.")
    return number


def _time(value, label):
    if type(value) is not str or STAMP.fullmatch(value) is None:
        raise TreasuryError(label + " must be YYYY-MM-DDTHH:MM:SSZ.")
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError as exc:
        raise TreasuryError(label + " is not a valid UTC calendar time.") from exc


def _fx(request):
    base = _currency(request["base_currency"], "base_currency")
    as_of, quoted = _time(request["as_of"], "as_of"), _time(request["fx_as_of"], "fx_as_of")
    maximum = request["max_fx_age_seconds"]
    if type(maximum) is not int or not 0 <= maximum <= MAX_FX_AGE_SECONDS:
        raise TreasuryError("max_fx_age_seconds must be an integer in0..604800.")
    age = int((as_of - quoted).total_seconds())
    if age < 0 or age > maximum:
        raise TreasuryError("FX declaration is future-dated or older than the caller's permitted age.")
    raw = request["fx_rates"]
    if type(raw) is not dict or not 1 <= len(raw) <= MAX_FX_RATES:
        raise TreasuryError("fx_rates must contain1..100 direct rates.")
    rates = {_currency(code, "rate currency"): _decimal(rate, "FX rate", positive=True)
             for code, rate in raw.items()}
    if base not in rates or rates[base] != 1:
        raise TreasuryError("The base currency must have an explicit FX rate of1.")
    return base, rates, age


def _limits(raw, groups, label):
    if type(raw) is not dict or set(raw) != set(groups):
        raise TreasuryError(label + " must explicitly cover every observed scope, with no unknown keys.")
    result = {}
    for key, limits in raw.items():
        _identifier(key, label + " key")
        _fields(limits, {"max_weight", "max_value"}, label + " entry")
        weight, value = limits["max_weight"], limits["max_value"]
        if weight is None and value is None:
            raise TreasuryError("Each scope requires at least one explicit limit.")
        result[key] = (None if weight is None else _decimal(weight, "max_weight", cap=True),
                       None if value is None else _decimal(value, "max_value"))
    return result


def _evaluate(groups, limits, total, label):
    rows = []
    for key, value in sorted(groups.items()):
        max_weight, max_value = limits[key]
        thresholds = ([max_weight * total] if max_weight is not None else []) + ([max_value] if max_value is not None else [])
        permitted = min(thresholds)
        exceeded = []
        if max_weight is not None and value > max_weight * total:
            exceeded.append("max_weight")
        if max_value is not None and value > max_value:
            exceeded.append("max_value")
        rows.append({label: key, "gross_exposure_base": str(value), "weight": str(value / total),
                     "max_weight": None if max_weight is None else str(max_weight),
                     "max_value_base": None if max_value is None else str(max_value),
                     "maximum_permitted_value_at_current_total": str(permitted),
                     "signed_headroom_base": str(permitted - value),
                     "minimum_reallocation_outside_scope_at_constant_total": str(max(Fraction(0), value - permitted)),
                     "breached": bool(exceeded), "breached_limits": exceeded})
    return rows


def analyze(request):
    """Check exact gross amounts and caller-defined scope limits without I/O."""
    _fields(request, {"schema_version", "as_of", "base_currency", "fx_as_of", "max_fx_age_seconds", "fx_rates",
                      "exposures", "counterparty_limits", "group_limits"}, "request")
    if request["schema_version"] != SCHEMA_VERSION:
        raise TreasuryError("Unsupported schema_version; expected string1.0.")
    base, rates, age = _fx(request)
    exposures = request["exposures"]
    if type(exposures) is not list or not 1 <= len(exposures) <= MAX_EXPOSURES:
        raise TreasuryError("exposures must contain1..10000 entries.")
    seen, accounts = set(), set()
    counterparty_groups = {}
    counterparties, groups, instruments, currencies = {}, {}, {}, {}
    normalized = []
    total = Fraction(0)
    for item in exposures:
        _fields(item, {"exposure_id", "account_id", "counterparty_id", "group_id", "currency", "amount", "instrument_type"}, "exposure")
        exposure_id = _identifier(item["exposure_id"], "exposure_id")
        if exposure_id in seen:
            raise TreasuryError("Duplicate exposure_id.")
        seen.add(exposure_id)
        account_id = _identifier(item["account_id"], "account_id")
        accounts.add(account_id)
        counterparty = _identifier(item["counterparty_id"], "counterparty_id")
        group = _identifier(item["group_id"], "group_id")
        if counterparty in counterparty_groups and counterparty_groups[counterparty] != group:
            raise TreasuryError("A counterparty must have one consistent caller-declared group.")
        counterparty_groups[counterparty] = group
        currency = _currency(item["currency"], "exposure currency")
        if currency not in rates:
            raise TreasuryError("Missing explicit FX rate for exposure currency.")
        instrument = item["instrument_type"]
        if type(instrument) is not str or instrument not in INSTRUMENT_TYPES:
            raise TreasuryError("Unsupported instrument_type.")
        amount = _decimal(item["amount"], "amount", positive=True)
        value = amount * rates[currency]
        total += value
        counterparties[counterparty] = counterparties.get(counterparty, Fraction(0)) + value
        groups[group] = groups.get(group, Fraction(0)) + value
        instruments[instrument] = instruments.get(instrument, Fraction(0)) + value
        currencies[currency] = currencies.get(currency, Fraction(0)) + value
        if len(counterparties) > MAX_COUNTERPARTIES or len(groups) > MAX_GROUPS:
            raise TreasuryError("At most1000 counterparties and1000 groups are supported.")
        normalized.append({"exposure_id": exposure_id, "account_id": account_id, "counterparty_id": counterparty,
                           "group_id": group, "currency": currency, "instrument_type": instrument,
                           "amount_local": str(amount), "fx_to_base": str(rates[currency]), "gross_exposure_base": str(value)})
    counterparty_limits = _limits(request["counterparty_limits"], counterparties, "counterparty_limits")
    group_limits = _limits(request["group_limits"], groups, "group_limits")
    counterparty_rows = _evaluate(counterparties, counterparty_limits, total, "counterparty_id")
    group_rows = _evaluate(groups, group_limits, total, "group_id")
    for row in counterparty_rows:
        row["group_id"] = counterparty_groups[row["counterparty_id"]]
    return {"schema_version": SCHEMA_VERSION, "component_version": COMPONENT_VERSION,
            "arithmetic": "exact_decimal_input_rational_output", "as_of": request["as_of"], "base_currency": base,
            "fx_as_of": request["fx_as_of"], "fx_age_seconds": age,
            "fx_quote_convention": "base_currency_units_per_one_source_currency_unit",
            "gross_exposure_base": str(total), "exposure_count": len(exposures), "account_count": len(accounts),
            "counterparty_count": len(counterparties), "group_count": len(groups),
            "normalized_exposures": sorted(normalized, key=lambda row: row["exposure_id"]),
            "counterparty_exposures": counterparty_rows, "group_exposures": group_rows,
            "instrument_exposures": [{"instrument_type": key, "gross_exposure_base": str(value), "weight": str(value / total)}
                                     for key, value in sorted(instruments.items())],
            "currency_exposures": [{"currency": key, "gross_exposure_base": str(value), "weight": str(value / total)}
                                   for key, value in sorted(currencies.items())],
            "all_configured_limits_satisfied": not any(row["breached"] for row in counterparty_rows + group_rows),
            "limitations": [
                "Amounts, identifiers, counterparty-group relationships, instrument types, FX and timestamps are caller declarations.",
                "All amounts are positive gross exposures. No liability netting, guarantees, collateral offsets or derivative look-through is inferred.",
                "No external balances, market rates, bank financial condition, credit ratings or legal group relationships are verified.",
                "Limits are caller configuration, not regulatory, deposit-insurance or investment recommendations.",
                "Each excess assumes unchanged total and movement outside that scope. Counterparty and group excesses overlap and must not be added.",
                "No feasible transfer destination, trade, cash movement, insurance coverage or global remediation plan is supplied.",
            ]}
