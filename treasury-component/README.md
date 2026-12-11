# PRL Treasury Concentration 0.1.0

A standalone, zero-dependency checker for supplied corporate-treasury exposure snapshots. It normalizes positive gross exposures with caller-supplied FX, aggregates counterparties and declared related groups, and compares them with explicit percentage and absolute limits.

## Run

```bash
python -m prl_treasury_concentration < examples/treasury_limits.json
```

Python API: `from prl_treasury_concentration import analyze, TreasuryError`. The installed command is `prl-treasury-concentration`. The CLI returns `{status:"OK",result:...}` or a structured `INVALID_INPUT` error with exit2. It performs no network request, file mutation, trade or transfer.

## Contract

Schema1.0 requires `as_of`, `base_currency`, `fx_as_of`, `max_fx_age_seconds`, `fx_rates`, `exposures`, `counterparty_limits` and `group_limits`. Each exposure supplies exposure_id, account_id, counterparty_id, group_id, currency, amount and instrument_type. Exposure IDs are globally unique; one counterparty must map to one declared group throughout the snapshot. Instruments are `deposit`, `money_market_fund`, `treasury_security` or `other`; these are caller labels, not verified economic classifications or insurance statements.

Amounts and FX rates are strictly positive decimal strings, at most18 integer and8 fractional digits. Rates mean base-currency units for one source-currency unit. Every exposure currency needs an explicit rate, including the base at1. Currency identifiers are syntactically checked uppercase three-letter labels; no registry lookup is made. The declared quote timestamp must be no later than as_of and within the caller's stated age bound of0..604800 seconds.

Each observed counterparty and group needs exactly one configured limit entry with fields `max_weight` and `max_value`. One may be null, but both cannot be null. Weight limits are strings in[0,1], and absolute limits are nonnegative decimal strings in base-currency units. Unused/missing scope keys and unsupported extra fields are rejected. No default bank limit or regulatory threshold is invented.

The interface accepts1..10000 exposures, at most1000 counterparties and1000 groups,100 FX rates and4MiB of CLI JSON. Every identity is a bounded uppercase ASCII string. Negative balances, liability netting, float amounts, booleans in numeric fields, duplicate JSON keys, stale rates, inconsistent grouping and incomplete limits are rejected.

## Exact outputs

Every monetary or ratio output is an exact reduced rational string. The response includes normalized exposures, instrument/currency totals, counterparty/group rows, signed headroom and breaches of each configured limit. LetT be total exposure andV one scope's exposure. With active weight capc and absolute capM, the maximum allowed value is the smaller ofc*T andM, using whichever constraints are present. The independent excess is `max(0,V-allowed)`.

The synthetic example has total450USD. BANK_A aggregates220USD from two currencies and exceeds its tighter weight limit by40USD. The declared GROUP_A combines BANK_A andBANK_B to300USD, exceeding its group limit by30USD. BANK_C exceeds its absolute140USD limit by10USD. GROUP_C equals its150USD limit and is accepted. These individual excesses overlap and must not be summed.

The reported minimum reallocation assumes an unchanged total and movement outside the particular scope. The checker does not choose a feasible destination or solve a joint transfer plan. A counterparty can pass its own limit while its wider group breaches. Gross positive exposures are used throughout; no collateral, guarantees, liabilities or insured balances are netted.

This tool does not assess bank creditworthiness, insurance coverage, liquidity, suitability, regulatory compliance or actual legal group relationships. Limits and all source data remain caller declarations. No externally verified balance or market rate is claimed.

## Evaluation and build

The committed request and expected response are `examples/treasury_limits.json` and `examples/treasury_limits_expected.json`. JSON schemas describe syntax; semantic cross-record checks remain enforced by the API. The tests use independent exact monetary oracles, boundary cases, grouped exposures, input immutability, malformed input and isolated CLI calls.

```bash
python -m unittest discover -s tests -p 'test_*.py'
python evaluation-kit/build_wheel.py --output evaluation-kit/v15/build-a
```

This package can be installed without the risk or evidence package. Runtime requirements are empty; preinstalled build/test tools are development-only. Evaluation publication and ownership/commercial terms remain separately controlled by the owner.
