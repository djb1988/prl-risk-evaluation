"""Exact household aggregation and a declared tax-lot priority simulation.

No tax rates, tax liabilities, exemptions, withdrawals or jurisdiction rules are
inferred. Decimal inputs are scaled integers; rational output strings retain
fractional share/notional values without binary floating-point cancellation.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import re

from .contract import ContractError, _keys

SCALE = 100_000_000
VALUE_SCALE = SCALE * SCALE
MAX_ACCOUNTS = 1000
MAX_LOTS = 10_000
MAX_RATIONAL_BITS = 8192
DECIMAL = re.compile(r"(?:0|[1-9][0-9]{0,17})(?:\.[0-9]{1,8})?\Z")
IDENTIFIER = re.compile(r"[A-Z0-9][A-Z0-9._:-]*\Z")
ASSET_CLASSES = {"equity", "technology_equity", "bond", "cash", "tbill", "other"}
CATEGORIES = {"taxable", "tax_deferred", "tax_exempt"}
TIERS = ("declared_priority", "loss", "long_term_nonloss", "short_term_nonloss")


def _decimal(value, name, *, positive=False, cap=False):
    if not isinstance(value, str) or len(value) > 27 or not DECIMAL.fullmatch(value):
        raise ContractError(f"{name} must be a plain nonnegative decimal string with at most 18 integer and 8 fractional digits.")
    integer, _, fractional = value.partition(".")
    result = int(integer) * SCALE + int(fractional.ljust(8, "0"))
    if positive and result == 0:
        raise ContractError(f"{name} must be positive.")
    if cap and result > SCALE:
        raise ContractError("max_non_cash_weight must be between 0 and 1.")
    return result


def _identifier(value, name, maximum=64):
    if not isinstance(value, str) or len(value) > 256:
        raise ContractError(f"{name} must be a bounded identifier string.")
    clean = value.strip().upper()
    if not 1 <= len(clean) <= maximum or not IDENTIFIER.fullmatch(clean):
        raise ContractError(f"{name} has unsupported characters or length.")
    return clean


def _bounded(value):
    if value.numerator.bit_length() > MAX_RATIONAL_BITS or value.denominator.bit_length() > MAX_RATIONAL_BITS:
        raise ContractError("Exact rational aggregation exceeds the supported 8192-bit complexity boundary.")
    return value


def _text(numerator, denominator=1):
    value = _bounded(numerator if isinstance(numerator, Fraction) else Fraction(numerator, denominator))
    return str(value.numerator) if value.denominator == 1 else f"{value.numerator}/{value.denominator}"


def _add(first, second):
    return _bounded(first + second)


@dataclass(slots=True)
class _Lot:
    account_id: str
    category: str
    lot_id: str
    ticker: str
    asset_class: str
    shares: int
    price: int
    basis: int
    period: str
    value: int


@dataclass(slots=True)
class _Portfolio:
    accounts: dict
    groups: dict
    total: int
    cash: int
    lot_count: int


def _prepare(accounts):
    if not isinstance(accounts, list) or not 1 <= len(accounts) <= MAX_ACCOUNTS:
        raise ContractError("accounts must contain 1 through 1000 accounts.")
    clean_accounts, groups = {}, {}
    total = cash = lot_count = 0
    for account in accounts:
        _keys(account, {"account_id", "category", "lots"}, set(), "account")
        account_id = _identifier(account["account_id"], "account_id")
        if account_id in clean_accounts:
            raise ContractError("Duplicate normalized account_id.")
        category = account["category"]
        if not isinstance(category, str) or category not in CATEGORIES:
            raise ContractError("Unsupported caller-declared account category.")
        lots = account["lots"]
        if not isinstance(lots, list) or not lots or lot_count + len(lots) > MAX_LOTS:
            raise ContractError("Every account needs lots; the household supports at most 10000 lots.")
        lot_count += len(lots)
        clean = {"account_id": account_id, "category": category, "value": 0, "cash": 0, "groups": {}, "lot_count": len(lots)}
        seen = set()
        for raw in lots:
            _keys(raw, {"lot_id", "ticker", "asset_class", "shares", "price", "cost_basis_per_share", "holding_period"}, set(), "lot")
            lot_id = _identifier(raw["lot_id"], "lot_id")
            if lot_id in seen:
                raise ContractError("Duplicate normalized lot_id within an account.")
            seen.add(lot_id)
            ticker = _identifier(raw["ticker"], "ticker", 32)
            asset_class = raw["asset_class"]
            if not isinstance(asset_class, str) or asset_class not in ASSET_CLASSES:
                raise ContractError("Unsupported explicit asset_class.")
            period = raw["holding_period"]
            allowed = {"not_applicable"} if asset_class == "cash" else {"long_term", "short_term"}
            if not isinstance(period, str) or period not in allowed:
                raise ContractError("Cash requires not_applicable; non-cash holding_period must be long_term or short_term.")
            shares = _decimal(raw["shares"], "shares", positive=True)
            price = _decimal(raw["price"], "price", positive=True)
            basis = _decimal(raw["cost_basis_per_share"], "cost_basis_per_share")
            value = shares * price
            group = groups.get(ticker)
            if group is None:
                group = groups[ticker] = {"ticker": ticker, "asset_class": asset_class, "price": price,
                                          "shares": 0, "value": 0, "accounts": set(), "lots": []}
            elif group["price"] != price or group["asset_class"] != asset_class:
                raise ContractError("Every normalized ticker must use one price and asset_class across the household.")
            lot = _Lot(account_id, category, lot_id, ticker, asset_class, shares, price, basis, period, value)
            group["lots"].append(lot)
            group["shares"] += shares
            group["value"] += value
            group["accounts"].add(account_id)
            clean["value"] += value
            clean["groups"][ticker] = clean["groups"].get(ticker, 0) + value
            total += value
            if asset_class == "cash":
                clean["cash"] += value
                cash += value
        clean_accounts[account_id] = clean
    return _Portfolio(clean_accounts, groups, total, cash, lot_count)


def _metrics(values, total):
    values = sorted((value for value in values if value > 0), reverse=True)
    squares = sum(value * value for value in values)
    return {"position_count": len(values), "hhi": _text(squares, total * total),
            "effective_positions": _text(total * total, squares),
            "top1_weight": _text(values[0], total), "top5_weight": _text(sum(values[:5]), total)}


def _aggregate(portfolio, cap):
    holdings, breaches, non_cash = [], [], []
    for ticker, group in sorted(portfolio.groups.items()):
        value = group["value"]
        holdings.append({"ticker": ticker, "asset_class": group["asset_class"],
                         "shares": _text(group["shares"], SCALE), "price": _text(group["price"], SCALE),
                         "market_value": _text(value, VALUE_SCALE), "weight": _text(value, portfolio.total),
                         "account_count": len(group["accounts"]), "lot_count": len(group["lots"])})
        if group["asset_class"] != "cash":
            non_cash.append(value)
            if cap is not None and value * SCALE > portfolio.total * cap:
                breaches.append({"ticker": ticker, "weight": _text(value, portfolio.total),
                                 "minimum_sale_notional": _text(value * SCALE - portfolio.total * cap, SCALE * VALUE_SCALE)})
    accounts = []
    for account_id, account in sorted(portfolio.accounts.items()):
        values = [value for ticker, value in account["groups"].items() if portfolio.groups[ticker]["asset_class"] != "cash"]
        accounts.append({"account_id": account_id, "category": account["category"], "lot_count": account["lot_count"],
                         "total_market_value": _text(account["value"], VALUE_SCALE),
                         "cash_value": _text(account["cash"], VALUE_SCALE),
                         "concentration": _metrics([*values, account["cash"]], account["value"])})
    return {"account_count": len(portfolio.accounts), "lot_count": portfolio.lot_count,
            "ticker_count": len(portfolio.groups), "total_market_value": _text(portfolio.total, VALUE_SCALE),
            "cash_value": _text(portfolio.cash, VALUE_SCALE), "holdings": holdings, "accounts": accounts,
            "concentration": _metrics([*non_cash, portfolio.cash], portfolio.total),
            "cash_concentration_method": "all_cash_tickers_combined_into_one_bucket",
            "max_non_cash_weight": None if cap is None else _text(cap, SCALE), "cap_breaches": breaches}


def _rank(lot):
    if lot.category in {"tax_deferred", "tax_exempt"}:
        tier = 0
    elif lot.basis > lot.price:
        tier = 1
    elif lot.period == "long_term":
        tier = 2
    else:
        tier = 3
    # Price is identical within the ticker, so highest basis is exactly the
    # highest basis/price ratio. No floating-point ranking is necessary.
    return tier, -lot.basis, lot.account_id, lot.lot_id


def _remediate(portfolio, cap):
    trades, targets = [], []
    proceeds = dict.fromkeys(portfolio.accounts, 0)
    policy_gain = policy_proxy = pro_rata_gain = pro_rata_proxy = Fraction(0)
    minimum_sales = 0
    for ticker, group in sorted(portfolio.groups.items()):
        if group["asset_class"] == "cash":
            continue
        value = group["value"]
        needed = max(value * SCALE - portfolio.total * cap, 0)
        targets.append(value * SCALE - needed)
        if not needed:
            continue
        minimum_sales += needed
        remaining = needed
        price = group["price"]
        gain_numerator = proxy_numerator = 0
        total_gain_units = taxable_gain_units = 0
        for lot in group["lots"]:
            unrealized = lot.shares * (price - lot.basis)
            total_gain_units += unrealized
            if lot.category == "taxable":
                taxable_gain_units += unrealized
        denominator = value * SCALE * VALUE_SCALE
        pro_rata_gain = _add(pro_rata_gain, Fraction(needed * total_gain_units, denominator))
        pro_rata_proxy = _add(pro_rata_proxy, Fraction(needed * taxable_gain_units, denominator))
        for lot in sorted(group["lots"], key=_rank):
            if not remaining:
                break
            sale = min(remaining, lot.value * SCALE)
            remaining -= sale
            proceeds[lot.account_id] += sale
            gain = sale * (price - lot.basis)
            gain_numerator += gain
            included = lot.category == "taxable"
            if included:
                proxy_numerator += gain
            gain_denominator = SCALE * price * VALUE_SCALE
            trades.append({"account_id": lot.account_id, "account_category": lot.category,
                           "lot_id": lot.lot_id, "ticker": ticker, "priority_tier": TIERS[_rank(lot)[0]],
                           "sell_shares": _text(sale, SCALE * price * SCALE),
                           "sell_notional": _text(sale, SCALE * VALUE_SCALE),
                           "basis_allocated": _text(sale * lot.basis, gain_denominator),
                           "economic_realized_gain": _text(gain, gain_denominator),
                           "taxable_category_gain_proxy": _text(gain if included else 0, gain_denominator)})
        if remaining:
            raise ContractError("Internal allocation failed to meet the required sale notional.")
        policy_gain = _add(policy_gain, Fraction(gain_numerator, SCALE * price * VALUE_SCALE))
        policy_proxy = _add(policy_proxy, Fraction(proxy_numerator, SCALE * price * VALUE_SCALE))
    cash_by_account = []
    for account_id, account in sorted(portfolio.accounts.items()):
        initial = account["cash"] * SCALE
        cash_by_account.append({"account_id": account_id,
                                "initial_cash_value": _text(initial, SCALE * VALUE_SCALE),
                                "sale_proceeds": _text(proceeds[account_id], SCALE * VALUE_SCALE),
                                "ending_cash_value": _text(initial + proceeds[account_id], SCALE * VALUE_SCALE)})
    ending_cash = portfolio.cash * SCALE + minimum_sales
    total = portfolio.total * SCALE
    if sum(targets) + ending_cash != total or sum(proceeds.values()) != minimum_sales:
        raise ContractError("Internal exact value conservation check failed.")
    return {"policy": "declared_priority_then_loss_long_short",
            "model": "fixed_value_fractional_sales_cash_stays_in_source_account",
            "max_non_cash_weight": _text(cap, SCALE),
            "minimum_sale_notional": _text(minimum_sales, SCALE * VALUE_SCALE), "trades": trades,
            "cash_by_account": cash_by_account,
            "comparison": {
                "baseline": "proportional_sale_of_each_lot_within_each_capped_ticker",
                "policy_economic_realized_gain": _text(policy_gain),
                "pro_rata_economic_realized_gain": _text(pro_rata_gain),
                "policy_taxable_category_gain_proxy": _text(policy_proxy),
                "pro_rata_taxable_category_gain_proxy": _text(pro_rata_proxy),
                "hypothetical_gain_proxy_difference": _text(_add(pro_rata_proxy, -policy_proxy)),
            },
            "post_trade_concentration": _metrics([*targets, ending_cash], total),
            "post_trade_max_non_cash_weight": _text(max(targets, default=0), total),
            "cap_satisfied": all(value * SCALE <= total * cap for value in targets),
            "exact_value_conservation": True}


def aggregate_household_holdings(accounts, max_non_cash_weight=None):
    """Aggregate exact supplied lot values; optional explicit cap adds breaches."""
    cap = None if max_non_cash_weight is None else _decimal(max_non_cash_weight, "max_non_cash_weight", cap=True)
    return _aggregate(_prepare(accounts), cap)


def remediate_cap_tax_aware(accounts, max_non_cash_weight):
    """Return a hypothetical gain comparison under the declared priority rule."""
    cap = _decimal(max_non_cash_weight, "max_non_cash_weight", cap=True)
    return _remediate(_prepare(accounts), cap)
