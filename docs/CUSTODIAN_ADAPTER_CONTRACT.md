# Custodian adapter preview contract

This is standalone preview source in `prl_perpetual/custodian_adapter.py`. It is
not bundled into the existing Risk 0.4.0 or Evidence 0.2.0 wheel. It uses the
existing PRL schema-3.0 validator; install the PRL Risk wheel when using the file
outside this repository. The preview adds no third-party library dependency,
network request, authentication, credential handling or provider connection.

## Supported input boundary

Plaid: a supplied `/investments/holdings/get` response containing accounts,
holdings, securities and complete tax lots. Quantity, institution price and
institution value must reconcile. Each non-cash lot needs its ID, acquisition
timestamp, quantity and total cost basis. Missing lots or basis remain HOLD.
Cash comes from explicitly classified currency-cash holdings; an account's total
balance is used for reconciliation, not added again as cash.

SnapTrade: a caller-assembled list of `{account_id, positions, balances}` blocks
containing the actual `/positions/all` and `/balances/v2` response objects. Use
`instrument.kind`, `units`, `price`, `currency` and `tax_lots` from positions.
The position-level `cost_basis` is per-unit; the lot-level field is total basis.
Cash-equivalent positions can overlap cash balances, so this preview holds those
cases for explicit reconciliation. Borrowing, derivatives and multiple currencies
also remain HOLD. The old accountHoldings endpoint is deprecated; the new preview
does not consume its legacy shape.

Explicit custodian rows and CSV: provide the following columns in this order:

```text
account_id,account_category,currency,lot_id,ticker,asset_class,shares,price,cost_basis_per_share,acquired_at,holding_period
```

CSV and custody rows need declared account totals for reconciliation. Every
account must have positive-valued lots because that is the current v3 boundary.

## Explicit declarations

All entry points require `declarations` and `max_non_cash_weight`. Declarations
contain `complete: true`, a single `valuation_currency`, an `as_of` date and an
`accounts` mapping from actual account IDs to `taxable`, `tax_deferred` or
`tax_exempt`. Provider adapters additionally require `asset_classes` keyed by
security/instrument ID and `holding_periods[account_id][lot_id]` set to
`long_term` or `short_term`. Custodian/CSV inputs require `account_totals`.

These are caller declarations, not inferred legal classifications. A Roth label
does not automatically become tax-deferred. Acquisition dates remain in the
provenance envelope; the adapter does not derive a legal holding period from a
date. Account and lot IDs remain present, including original letter case; the
actual risk validator rejects conflicting normalized identifiers.

Use `parse_exact_json(raw_json)` for numeric provider JSON. Already parsed
binary floats are rejected. Strings, integers and finite `Decimal` values retain
fractional quantities and exact cents. No rounding occurs. Values or per-share
basis that cannot be represented exactly within v3's eight-decimal boundary are
held rather than silently approximated. Market values, lot quantities, aggregate
basis and account totals must agree where supplied.

## Result and scope

`READY` contains `request`, with exactly `schema_version: "3.0"`, `accounts` and
`max_non_cash_weight`. The actual existing `analyze_v3` function has accepted this
request. The surrounding provenance records source account/lot identity,
currencies, dates and exact totals; it is not passed into the strict request.
Currency cash is represented as units at price one with nominal basis one and a
generated cash-row label, not an invented custodian tax lot.

`HOLD` contains no usable request, a bounded reason and a required field path.
It never replaces missing basis with market value, fabricates tax dates or
classifications, truncates shares, converts currencies, or drops cash silently.

Verification is limited to synthetic examples following documented field shapes
and direct acceptance by the existing PRL contract. No live provider payload,
integration speed, buyer approval or production deployment is claimed. The
example fixtures are in `tests/test_v23_adapter.py`; their internally consistent
values are synthetic, not copied claims about an actual brokerage account.

## Primary schemas reviewed December 11, 2026 (Eastern)

- [Plaid Investments API](https://plaid.com/docs/api/products/investments/)
- [SnapTrade current positions](https://docs.snaptrade.com/reference/Account%20Information/AccountInformation_getAllAccountPositions)
- [SnapTrade current balances](https://docs.snaptrade.com/reference/Account%20Information/AccountInformation_getAccountBalancesV2)
- [SnapTrade legacy holdings deprecation](https://docs.snaptrade.com/reference/Account%20Information/AccountInformation_getUserHoldings)

Vendor schemas and optional field availability can change. Revalidate an actual
customer snapshot and provider version before using this preview operationally.
