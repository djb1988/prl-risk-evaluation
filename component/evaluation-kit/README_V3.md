# V3 exact household and tax-lot comparison kit

This component aggregates supplied account holdings and simulates a declared order of lot sales needed to meet a household non-cash ticker cap. It reports economic gains and a precisely defined comparison limited to caller-declared taxable categories. **It does not compute tax liability, prove tax exemption, optimize actual taxes or promise tax savings.**

## Quickstart and compatibility

From `PRL-HQ/components/risk_component`, using Python 3.10 or later:

```bash
python3 -m prl_risk_component.v3 < examples/v3_household.json
python3 -m unittest discover -s tests -v
```

Python callers use:

```python
from prl_risk_component import (
    ContractError, analyze_v3,
    aggregate_household_holdings, remediate_cap_tax_aware,
)

result = analyze_v3(request)
household = aggregate_household_holdings(request["accounts"], request["max_non_cash_weight"])
plan = remediate_cap_tax_aware(request["accounts"], request["max_non_cash_weight"])
```

The package/distribution is 0.3.0. The unchanged v1 API/CLI still returns schema 1.0 and engine 0.1.1; unchanged v2 still returns schema 2.0 and engine 0.2.0. New v3 is explicit: neither older CLI autodetects it. The 65 previous tests are retained, including every numerical/behavioral assertion. The one distribution-version expectation changes to 0.3.0; that narrow metadata adaptation is recorded separately from preservation of the engine response bytes.

## Input contract

The root requires exactly `schema_version: "3.0"`, `accounts`, and `max_non_cash_weight`. Unknown fields are rejected. A minimal lot is:

```json
{
  "schema_version": "3.0",
  "accounts": [{
    "account_id": "A1",
    "category": "taxable",
    "lots": [{
      "lot_id": "L1", "ticker": "AAA", "asset_class": "equity",
      "shares": "1", "price": "3", "cost_basis_per_share": "1",
      "holding_period": "long_term"
    }]
  }],
  "max_non_cash_weight": "0.20"
}
```

| Field/boundary | Supported contract |
|---|---|
| Accounts | 1–1,000; every account has at least one lot |
| Lots | At most 10,000 across the entire household |
| Account category | Exact caller declaration: `taxable`, `tax_deferred`, or `tax_exempt`; names such as IRA or Trust are not automatically classified |
| Account/lot IDs | Trim surrounding Python whitespace and uppercase; `[A-Z0-9][A-Z0-9._:-]*`, maximum 64 normalized characters; raw string at most 256 characters |
| Ticker | Same normalization, maximum 32 normalized characters |
| Identity uniqueness | Account IDs unique household-wide; lot IDs unique within an account; the same lot ID in different accounts is allowed |
| Asset class | Explicit `equity`, `technology_equity`, `bond`, `cash`, `tbill` or `other` |
| Shares, price, basis/share | Plain nonnegative decimal **strings**, up to 18 integer and 8 fractional digits; shares/price strictly positive, basis may be zero |
| Cap | Decimal string in [0,1], at most 8 fractional digits |
| Holding period | Caller-declared `long_term` or `short_term` for non-cash; `not_applicable` for cash; no holding period is derived from dates or tax law |
| Ticker consistency | One supplied price and asset class for each normalized ticker throughout the household |
| CLI | At most 4,194,304 UTF-8 input bytes; strict duplicate-key/nonfinite/JSON rejection; exit 0 `OK`, exit 2 `INVALID_INPUT` |

Numeric JSON literals, booleans, scientific notation, signs, leading zeros, or extra precision are not silently coerced. Use `"0.25"`, not `.25`, a binary float, or a percent string. All accounts use one caller-supplied valuation unit; there is no FX conversion. The independent count, precision and byte limits all apply. The [request schema](../schemas/v3-request.schema.json) describes structural rules; code additionally enforces normalized uniqueness, total lot count, cross-account consistency and arithmetic limits.

## Exact output

Numeric quantities are reduced rational strings: an integer such as `"70"` or a signed numerator/positive denominator such as `"31/3"`. A one-dollar sale at a three-dollar price is `sell_shares: "1/3"`; the engine does not round it into a finite decimal that would break conservation.

The root result has `household`, `remediation`, versions, arithmetic method and limitations. `household` includes normalized ticker holdings, account summaries, concentration and optional cap breaches. `remediation` includes per-lot share/notional/basis/gain values, per-account cash, an exact pro-rata comparison, and post-trade concentration. Counts and booleans remain ordinary JSON types. See the [response schema](../schemas/v3-response.schema.json) and [complete expected example](../examples/v3_household_expected.json).

Decimal inputs are scaled integers. All products, grouping, cap comparisons and cash totals are exact. Reduced rational comparisons preserve fractional lots and economic gains without binary floating-point cancellation. To bound resource growth, each intermediate or output rational numerator and denominator is limited to 8,192 bits. An unusually complex collection of unrelated partial-lot fractions can therefore produce a structured rejection even when its input count fits. The engine never substitutes an approximate result silently.

## Household concentration

For lot quantity \(q_l\), ticker price \(p_t\), and value \(v_l=q_lp_t\), ticker value is \(V_t=\sum_{l\in t}v_l\). Household total \(T\) includes cash. The reported ticker weight is \(V_t/T\).

The holdings list preserves normalized cash ticker groups. For concentration, however, all explicitly classified cash is combined into one bucket, both before and after planning. This prevents splitting cash identifiers from manufacturing diversification. HHI is the sum of squared bucket weights; its reciprocal is **effective positions**, never independent bets. Top-one/top-five weights are also exact.

A household ticker weight is the account-value-weighted average of the corresponding account weights. If every account passes the same correctly aggregated ticker cap, the household cannot breach that same cap. Consolidating account/lot records exposes total exposure; it does not create a mathematical exception to this weighted-average property.

## Cap-sale model and deterministic lot policy

The model fixes \(T\), all quoted prices and the valuation unit. It allows fractional sales from non-cash tickers, keeps proceeds in their source accounts, and exempts cash from this particular ticker cap. The minimum sale for ticker \(t\) at cap \(c\) is:

\[
S_t=\max(V_t-cT,0).
\]

Every feasible sale-only plan must remove at least that much from each breached ticker; selling exactly \(S_t\) from each attains the lower bound simultaneously. This is a minimum **notional** statement for the stated cap model, not a global tax or HHI optimum.

Within each capped ticker, sale selection follows these declared tiers:

1. Lots in caller-designated `tax_deferred` or `tax_exempt` accounts.
2. Remaining loss lots: supplied basis/share exceeds supplied price.
3. Remaining `long_term` non-loss lots.
4. Remaining `short_term` non-loss lots.

Within a tier, highest basis/price ratio goes first, then normalized account ID and lot ID break ties. Since a ticker has one price, integer basis ordering is exactly ratio ordering. The response lists tickers in normalized order and their selected lots in policy order. The final selected lot can be fractional. Cash is never selected; T-bills are non-cash for this model unless the caller's asset classification explicitly differs, and ticker names do not decide classification.

The tier order can prefer a gain in one category before a loss elsewhere or a larger long-term gain before a smaller short-term gain. Consequently, the declared policy is **not** a global realized-gain minimizer. Tests include examples where the comparison is negative.

## Gain comparison, without a tax-savings assertion

For sold notional \(s_l\), supplied basis/share \(b_l\) and price \(p_t\), modeled economic realized gain is:

\[
G_l=s_l\left(1-\frac{b_l}{p_t}\right).
\]

`policy_economic_realized_gain` includes every selected lot, including the priority categories. `policy_taxable_category_gain_proxy` includes only lots whose caller-declared category is `taxable`. Exclusion from that proxy is a definition of the comparison, **not** a claim that the other account has zero actual tax, qualifies for exemption, or permits tax-free withdrawal.

The pro-rata baseline sells the **same required notional for each breached ticker**, taking the same fraction \(S_t/V_t\) from every lot in that ticker. Its economic and taxable-category gain fields use the same definitions. The signed comparison is:

\[
\text{hypothetical gain proxy difference}
=G_{\mathrm{pro\ rata,\ taxable\ category}}
-G_{\mathrm{policy,\ taxable\ category}}.
\]

A positive number means a lower included gain under this model; a negative number means a higher included gain. Neither sign translates into tax dollars. No tax rates, wash-sale rules, related-party/household attribution, jurisdiction, loss limitations, fees, slippage, lot-size restrictions, settlement constraints, account eligibility, withdrawals or transfers are modeled. The returned deltas are analytical outputs, not executable orders.

## Exact acceptance example

The six-lot fixture has household value 200: AAA value 120 and cash 80. A 25% cap requires 70 of AAA sales. The policy takes priority lot P1 for 20, loss lot L1 for 20, and the higher-basis long-term lot L2 for 30.

| Exact fixture result | Value |
|---|---:|
| Starting HHI | 13/25 |
| Minimum notional sold | 70 |
| Policy economic gain | 11 |
| Policy taxable-category gain proxy | −1 |
| Pro-rata economic gain | 49/3 |
| Pro-rata taxable-category gain proxy | 28/3 |
| Hypothetical gain proxy difference | 31/3 |
| Ending cash, priority / taxable accounts | 20 / 130 |
| Post-trade HHI | 5/8 |

Cash accumulation increases this fixture's HHI even though the non-cash cap is satisfied. Source-account cash, total sale notional and total value reconcile exactly.

## Actual benchmark and build recipe

```bash
python3 evaluation-kit/benchmark_household.py --positions 10000 --accounts 50 --repeats 25 --cli-repeats 5 --memory-repeats 3
python3 evaluation-kit/build_wheel.py --output dist
```

The observed fixture has **10,000 account/ticker positions in 50 accounts, 200 distinct household tickers and 5,000 sale records**. On the recorded CPython 3.12.16/Linux x86_64 host:

| Actual measurement | Repetitions | Median | p95 / peak |
|---|---:|---:|---:|
| Validation + exact aggregation | 25 | 49.178 ms | 58.834 ms p95 |
| Complete exact plan and comparison | 25 | 85.210 ms | 89.519 ms p95 |
| CLI including process, JSON and pipes | 5 | 146.683 ms | 227.652 ms p95 |
| Parse/plan/encode Python tracked allocations | 3 | 13,101,603 bytes | 13,101,603 bytes maximum |

The requested aggregation median target of 100 ms was met on this measured workload. This is not an SLA, cross-platform guarantee or buyer-time-savings estimate. The 1,457,851-byte input and 1,441,406-byte output are synthetic. Memory excludes the pre-existing raw input and interpreter/RSS overhead. Raw samples and exact source hashes are in [PRODUCT_BENCHMARK_10000_50.json](../../../logs/v10-verification/PRODUCT_BENCHMARK_10000_50.json).

The wheel helper requires preinstalled build tooling, uses no index/dependency download, and fixes `SOURCE_DATE_EPOCH=315532800` plus hash seed zero. Runtime third-party dependencies remain empty. Reproducibility requires the same source, Python and recorded build-tool versions. After building:

```bash
python3 -m venv EVAL_ENV
EVAL_ENV/bin/python -m pip install --no-index --no-deps dist/prl_risk_component-0.3.0-py3-none-any.whl
EVAL_ENV/bin/python -m prl_risk_component.v3 < examples/v3_household.json
```

On Windows the environment interpreter path is `EVAL_ENV\Scripts\python.exe`; the recorded execution is Linux only. Publishing or installing the wheel does not supply missing rights evidence, buyer acceptance or institutional validation. The v10 product receipts retain actual tests, source preservation, two builds and isolated installed-package acceptance separately from any later release or commercial outcome.
