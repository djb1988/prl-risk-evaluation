"""Minimum sales for a single non-cash position cap at fixed portfolio value.

For each non-cash position, 0 <= x_i <= v_i and x_i <= c*T. Every feasible
solution must sell at least max(v_i-c*T, 0). Taking x_i=min(v_i,c*T) attains
all those lower bounds simultaneously; their sum is the minimum sale notional.
Cash receives proceeds and is exempt from this particular cap. This does not
minimize full-portfolio HHI or top-five concentration.
"""
from __future__ import annotations

import math

from .concentration import apply_limits, checked_sum, measure
from .contract import ContractError, _keys, _number


def minimum_sales_to_cash(positions, total, request, limits):
    _keys(request, {"max_non_cash_weight"}, set(), "rebalance")
    cap = _number(request["max_non_cash_weight"], "max_non_cash_weight", lower=0, upper=1)
    threshold = cap * total
    # Multiplication then division can round to opposite sides of the cap.
    # Direct target values down by at most the necessary binary64 step(s).
    while threshold > 0 and threshold / total > cap:
        threshold = math.nextafter(threshold, 0.0)
    trades, remaining, initial_cash = [], [], []
    for row in positions:
        value = row["market_value"]
        if row["asset_class"] == "cash":
            initial_cash.append(value)
            continue
        target = min(value, threshold)
        remaining.append(target)
        sale = value - target
        if sale > 0:
            shares = row["shares"] if sale == value else sale / row["price"]
            if not math.isfinite(shares) or shares <= 0:
                raise ContractError("Indicative share delta overflows or underflows.")
            trades.append({
                "ticker": row["ticker"], "current_market_value": value,
                "target_market_value": target, "target_weight": target / total,
                "sell_notional": sale,
                "sell_shares": min(row["shares"], shares),
            })
    sales = checked_sum((trade["sell_notional"] for trade in trades), "Sale notional")
    cash_before = checked_sum(initial_cash, "Initial cash")
    # Sum original terms once: separately rounded cash_before and sales can
    # double-round their combined total above the starting portfolio value.
    # Do not subtract remaining assets from a rounded total: that can erase a
    # small genuine cash balance beside a much larger unchanged holding.
    cash_after = checked_sum([*initial_cash, *(trade["sell_notional"] for trade in trades)], "Target cash")
    aggregation_residual = checked_sum((cash_after, -cash_before, -sales), "Cash rounding residual")
    value_residual = checked_sum([total, -cash_after, *(-value for value in remaining)], "Value rounding residual")
    # Aggregate cash into one bucket for the post-trade concentration view.
    # Otherwise splitting cash across tickers could manufacture diversification.
    after = apply_limits(measure([*remaining, cash_after], total), limits)
    return {
        "model": "fixed_value_fractional_sales_to_cash",
        "optimized_constraint": "max_non_cash_weight",
        "max_non_cash_weight": cap,
        "minimum_sale_notional": sales,
        "minimum_sale_fraction": sales / total,
        "non_cash_cap_satisfied": all(value / total <= cap for value in remaining),
        "value_rounding_residual": value_residual,
        "trades": trades,
        "cash": {"before_market_value": cash_before, "sale_proceeds": sales,
                 "after_market_value": cash_after, "after_weight": cash_after / total,
                 "aggregation_rounding_residual": aggregation_residual},
        "post_trade_concentration": after,
        "assumptions": [
            "Starting total and quoted prices fixed; fractional sales only; no purchases or withdrawals.",
            "No fees, taxes, price impact, settlement delay, liquidity constraints, or minimum lot sizes.",
            "All cash holdings and sale proceeds aggregate into one cash bucket; cash is exempt from this cap.",
            "Minimum is for the single non-cash cap only; HHI/top-five/all-position alerts may persist or worsen.",
            "Binary64 arithmetic; a target is rounded downward when required to satisfy the cap.",
            "Cash sums original holdings and individual sale terms once; signed rounding residuals reconcile displayed aggregates.",
            "Share deltas are indicative at input prices; not executable trade orders.",
        ],
    }
