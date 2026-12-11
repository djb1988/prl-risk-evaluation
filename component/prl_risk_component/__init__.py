"""PRL distribution 0.4.0 with preserved v1/v2/v3 engines and opt-in schema 4.0."""
from .contract import ContractError, analyze

__version__ = "0.4.0"


def analyze_v2(request):
    """Load the new engine only on explicit invocation; keep v1 imports stable."""
    from .v2 import analyze_v2 as implementation
    return implementation(request)


def analyze_v3(request):
    from .v3 import analyze_v3 as implementation
    return implementation(request)


def analyze_v4(request):
    from .v4 import analyze_v4 as implementation
    return implementation(request)


def aggregate_household_holdings(accounts, max_non_cash_weight=None):
    from .household import aggregate_household_holdings as implementation
    return implementation(accounts, max_non_cash_weight)


def remediate_cap_tax_aware(accounts, max_non_cash_weight):
    from .household import remediate_cap_tax_aware as implementation
    return implementation(accounts, max_non_cash_weight)


__all__ = ["ContractError", "analyze", "analyze_v2", "analyze_v3", "analyze_v4", "aggregate_household_holdings",
           "remediate_cap_tax_aware", "__version__"]
