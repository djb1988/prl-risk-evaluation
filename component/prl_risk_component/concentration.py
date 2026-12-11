"""Position concentration, not correlation or independent risk attribution."""
from __future__ import annotations

import math

from .contract import ContractError, _keys, _number

LIMIT_METRICS = {
    "max_hhi": "hhi",
    "max_top1_weight": "top1_weight",
    "max_top5_weight": "top5_weight",
}


def checked_sum(values, label):
    try:
        result = math.fsum(values)
    except (OverflowError, ValueError) as exc:
        raise ContractError(f"{label} exceeds the finite numeric range.") from exc
    if not math.isfinite(result):
        raise ContractError(f"{label} exceeds the finite numeric range.")
    return result


def measure(values, total):
    """Measure nonnegative position values against their fixed total.

    Zero target positions are omitted. Cash is included when supplied in values.
    Bounds are clipped only for binary64 roundoff at mathematical endpoints.
    """
    weights = sorted((value / total for value in values if value > 0), reverse=True)
    if not weights:
        raise ContractError("Concentration requires positive portfolio value.")
    hhi = min(1.0, checked_sum((w * w for w in weights), "HHI"))
    return {
        "positive_position_count": len(weights),
        "hhi": hhi,
        "effective_positions": min(float(len(weights)), 1.0 / hhi),
        "top1_weight": weights[0],
        "top5_weight": min(1.0, checked_sum(weights[:5], "Top-five weight")),
    }


def validate_limits(limits):
    if limits is None:
        return None
    _keys(limits, set(LIMIT_METRICS), set(), "limits")
    return {key: _number(limits[key], key, lower=0, upper=1) for key in LIMIT_METRICS}


def apply_limits(metrics, limits):
    """Report each supplied ceiling. Equality passes; no hidden tolerance."""
    if limits is None:
        return {**metrics, "limits": None, "within_supplied_limits": None, "alerts": []}
    alerts = [
        {"metric": metric, "observed": metrics[metric], "limit": limits[key],
         "breached": metrics[metric] > limits[key]}
        for key, metric in LIMIT_METRICS.items()
    ]
    return {**metrics, "limits": dict(limits),
            "within_supplied_limits": not any(item["breached"] for item in alerts),
            "alerts": alerts}
