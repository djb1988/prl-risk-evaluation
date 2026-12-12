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

## Security identity and ticker aggregation

The existing schema-3.0 calculation aggregates every supplied account by ticker
after `strip().upper()` normalization. A ticker alone does not establish security
identity. Before creating a provider request, this preview retains Plaid
`security_id` or SnapTrade `instrument.id` and checks the entire supplied
household. Different IDs from the same provider that map to the same normalized
non-cash ticker return `HOLD` with
`AMBIGUOUS_PROVIDER_SECURITY_IDENTITIES_FOR_TICKER`. One provider ID mapped to
conflicting normalized tickers also returns `HOLD`. Provider IDs retain their
original case; ticker normalization is not applied to them.

Repeated holdings of the same provider security ID and normalized ticker across
accounts remain supported. Different IDs are treated as ambiguous: they are not
asserted to represent different economic securities. Resolve the mapping against
the source records before supplying an explicit canonical input. The preview
does not match identities across providers, and an ID from one provider is not
compared with an ID from another provider.

Explicit custodian rows and CSV have no provider security-ID column. Their
required input assumption is that every normalized non-cash ticker already
denotes exactly one security across all supplied accounts. The caller must
resolve symbol collisions and identity mappings before using those entry points;
the adapter cannot independently verify this assumption. `READY` records
`security_identity.mode: "caller_canonical_ticker_assumption"` in provenance.
It does not certify identity merely because quantities and totals reconcile.

Declared currency cash is excluded from the non-cash identity collision check
and still undergoes the existing currency, amount and account-total checks.
Plaid cash security IDs remain in provenance. SnapTrade balance cash has no
instrument ID; its provenance records a null ID and `declared_currency_cash`.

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
currencies, dates, exact totals, normalized ticker, provider namespace and
original provider security ID where available. It is not passed into the strict
request. The `security_identity` envelope states the mapping scope and assumptions.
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

The identity regression uses two different provider IDs with the same symbol,
each worth USD100 at a USD10 price, and a 60% non-cash cap. The previous projection
merged them and modeled a USD80 sale; the distinct-symbol reference models no
sale. Both provider entry points now hold that ambiguous snapshot before invoking
the calculation. Separate tests preserve same-security aggregation across
accounts, declared cash and the explicit-row canonical ticker assumption.

## Primary schemas reviewed December 11, 2026 (Eastern)

- [Plaid Investments API](https://plaid.com/docs/api/products/investments/)
- [SnapTrade current positions](https://docs.snaptrade.com/reference/Account%20Information/AccountInformation_getAllAccountPositions)
- [SnapTrade current balances](https://docs.snaptrade.com/reference/Account%20Information/AccountInformation_getAccountBalancesV2)
- [SnapTrade legacy holdings deprecation](https://docs.snaptrade.com/reference/Account%20Information/AccountInformation_getUserHoldings)

Vendor schemas and optional field availability can change. Revalidate an actual
customer snapshot and provider version before using this preview operationally.
