# PRL Risk Component 0.4.0

The new opt-in schema 4.0 performs exact FX-normalized household aggregation and independent ticker, sector and asset-class cap checks. The distribution keeps the original v1/v2/v3 engines and their response bytes unchanged. Schema 3.0 still supplies the existing lot-priority simulation; schema 4.0 is an exposure interface and does not silently reinterpret tax lots.

## Run the new interface

```bash
python -m prl_risk_component.v4 < examples/v4_multicurrency.json
```

Python callers use `from prl_risk_component import analyze_v4`. The CLI returns an `OK` envelope with `result`; malformed input returns `INVALID_INPUT`, exit2 and no traceback. The fixture and complete expected result are under `examples/`; request and response schemas are under `schemas/`. The installed console command is `prl-risk-v4`.

## Exact input contract

The request requires schema_version `4.0`, UTC `as_of` and `fx_as_of`, a three-letter uppercase `base_currency`, `max_fx_age_seconds`, explicit `fx_rates`, accounts, `max_non_cash_weight`, `sector_caps` and `asset_class_caps`. Each account has a unique uppercase account_id and a nonempty list of positions. Each position supplies position_id, ticker, currency, market_value, sector and asset_class. Position IDs must be unique within an account. A ticker must have one consistent sector and asset-class classification across accounts.

Market values and rates are plain positive decimal strings, with at most18 integer and8 fractional digits. Caps are decimal strings in[0,1]. No binary floating-point amounts, exponents, negative values, Boolean substitutes, duplicate JSON keys or missing classifications are accepted. Account and position identities are bounded ASCII strings; they are not silently normalized. Cash positions use asset_class `cash` and sector `CASH`; non-cash positions cannot use that sector.

An FX rate means **base-currency units per one source-currency unit**. An explicit base rate of1 is mandatory, and every position currency needs a rate. Timestamps and permitted age are caller declarations; the engine checks their internal age consistency, not the current market accuracy of the data. The permitted age is an integer between0 and604800 seconds. Currency identifiers receive syntax validation, not registry verification. Foreign exposures are normalized as local market value multiplied by the direct supplied rate.

The interface accepts at most1000 accounts,10000 positions,100 FX rates and4MiB of CLI input. Sector/class cap mappings may cover selected observed groups; absent groups are rejected as configuration errors, and uncapped groups are explicitly reported. Missing labels are rejected rather than assigned to a fallback bucket.

## Result and assumptions

All monetary, ratio and concentration outputs are exact reduced rational strings. The synthetic example totals323USD:140 in accountA_US and183 inB_EU. ALPHA aggregates to208USD across USD and EUR positions. Its0.4 ticker cap excess is394/5USD; the TECH sector excess at0.5 is93/2USD. Currency, account and asset totals reconcile exactly.

For a group with valueV, totalT and capc, the independent excess is `max(0,V-c*T)`. It is the amount that would have to leave that group while the portfolio total remains unchanged. The interface does not select a destination, construct an executable trade, or prove joint feasibility. Ticker, sector and asset-class constraints overlap; their excess amounts must not be added. Cash-cap excesses likewise require movement outside cash, not another sale into cash.

HHI combines all cash tickers into one cash bucket and reports the reciprocal as effective positions. It does not count independent bets. No market data, tax calculation, suitability decision, credit judgment, derivative look-through or regulatory approval is supplied.

## Compatibility and validation

The old `python -m prl_risk_component`, `.v2` and `.v3` entry points continue to identify their original engine versions. Distribution version0.4.0 adds `.v4`; it does not alter the old engine response contracts. The original v3 fixture remains byte-equivalent at the response-object level, and legacy CLI response hashes remain checked by the retained tests.

```bash
python -m unittest discover -s tests -p 'test_*.py'
python evaluation-kit/build_wheel.py --output evaluation-kit/v15/build-a
```

There are zero third-party runtime dependencies. Build/test tools are separate development dependencies. The package ships evaluation code and does not itself grant production, source or ownership rights. Published commercial terms, if any, remain separately controlled by the owner.

## Earlier interface documentation

The existing v1/v2/v3 documentation below is retained for those explicit interfaces.

# PRL risk component 0.3.0 — household and lot simulation

Distribution 0.3.0 adds exact household aggregation and a deterministic lot-priority gain comparison. It has zero third-party runtime dependencies. Numeric v3 inputs are decimal strings; monetary, share and concentration outputs are exact reduced rational strings. It does not calculate tax liability or guarantee tax savings.

```bash
python3 -m prl_risk_component.v3 < examples/v3_household.json
python3 -m unittest discover -s tests -v
```

| Explicit interface | Response schema / engine |
|---|---|
| `analyze(request)` / `prl-risk` | Unchanged 1.0 / 0.1.1 |
| `analyze_v2(request)` / `prl-risk-v2` | Unchanged 2.0 / 0.2.0 |
| `analyze_v3(request)` / `prl-risk-v3` | New 3.0 / 0.3.0 |
| `aggregate_household_holdings(accounts, max_non_cash_weight=None)` | Exact account/ticker rollup |
| `remediate_cap_tax_aware(accounts, max_non_cash_weight)` | Exact hypothetical sale/gain comparison |

`__version__` and wheel metadata correctly identify distribution 0.3.0. All previous calculation/CLI source files are byte-identical. Every existing test remains; only the old test asserting the distribution version was updated from 0.2.0 to 0.3.0. Sample v1/v2 CLI response bytes are unchanged, including the earlier cash-rounding fixes.

See the [v3 evaluation kit and exact contract](evaluation-kit/README_V3.md), [input schema](schemas/v3-request.schema.json), [response schema](schemas/v3-response.schema.json), and [synthetic input](examples/v3_household.json) / [expected response](examples/v3_household_expected.json). Prior v2 documentation and receipts below remain historical evidence for that engine; they are not substituted for the new v3 measurements.

## Preserved v2 interface and prior evaluation context

Package 0.2.0 contains two explicitly selected contracts. The original `analyze(request)` and `python -m prl_risk_component` retain schema 1.0 and the unchanged 0.1.1 calculation engine. Their response `component_version` remains `0.1.1`, identifying that frozen engine. The package's `__version__` and distribution metadata are `0.2.0`. New `analyze_v2(request)` and `python -m prl_risk_component.v2` return schema 2.0 / component 0.2.0. Neither CLI guesses a contract from the request.

The v2 API adds four fully disclosed **illustrative** stress vectors, complete custom per-ticker vectors, HHI / effective-position count / top-one / top-five threshold alerts, and a minimum-sale calculation for a single non-cash position cap under a fixed-value cash model. These are private evaluation capabilities, not historical calibration or a production/institutional certification.

```bash
python3 -m prl_risk_component < examples/two_positions.json
python3 -m prl_risk_component.v2 < examples/v2_custom.json
python3 -m unittest discover -s tests -v
```

The [evaluation kit](evaluation-kit/README.md) includes a one-minute source quickstart, an offline wheel recipe, a repeated 10,000-position latency/peak-allocation receipt, structural JSON schemas, exact acceptance numbers, and an assumptions-based build-versus-license worksheet. The [v2 methods and contract](evaluation-kit/METHODS_AND_CONTRACT.md) explain every shock and the optimization proof. No release or external source sharing occurs by running the kit.

## Preserved v1 behavior

This package places a versioned JSON/Python contract around the inspected risk calculations. It has no third-party runtime dependencies and does not use the dashboard, report-object protocol, controller, network, account credentials or customer data.

From this directory, run:

```bash
python3 -m prl_risk_component < examples/two_positions.json
python3 -m unittest discover -s tests -v
```

Optional local installation uses the included pyproject.toml. No package registry publication is authorized by this prototype.

## Input contract 1.0

The root object requires exactly schema_version (string "1.0"), holdings (1–10,000 records), and scenario. Each holding requires ticker, shares and price; sector is optional and defaults to Unclassified. Tickers normalize to uppercase; duplicate normalized tickers are rejected, so callers must aggregate lots first. Numbers must be finite JSON numbers, not booleans or strings. Shares and price must be positive. All positions must use the same caller-supplied valuation unit; there is no FX conversion.

The scenario requires name and shock. Shock is a fraction between -1 and 1 inclusive. Supported names are Broad market selloff, Technology drawdown, Rates shock, Inflation shock and Custom scenario. Technology and rates use the inspected fixed sector-string heuristics; the other names apply a uniform shock. Unknown fields or unsupported inputs produce a structured rejection, not an inferred default.

The CLI accepts at most 1 MiB of UTF-8 JSON from stdin and rejects duplicate object keys and nonfinite constants. Exit 0 returns status OK with result; exit 2 returns INVALID_INPUT. Python callers use analyze(request) and handle ContractError.

## Output and acceptance example

The two-position example values each position at 1,000, giving total market value 2,000 and HHI 0.5. A uniform -10% shock gives total P&L -200 and stressed total 1,800. Output includes schema/component versions, method, normalized position weights, applied shocks, P&L, stressed values and limitations.

This is deterministic sensitivity, not a calibrated loss probability, forecast, strategy, investment recommendation or institutionally validated risk system. It does not support shorts, derivatives, leverage, prices/FX retrieval, tenant isolation or trading execution.

Version 0.1.1 sums the surviving position values for the stressed portfolio total. At a near-total loss it calculates the surviving position from its remaining fraction. Total P&L and return are rounded independently, so adding the displayed P&L to the starting total can lose a small surviving balance.

## Provenance and distribution

_core.py is a byte-for-byte copy of risk_core.py inspected at repository checkpoint 389a467ffb2517c06765847f6c0a19ebaac9ae58, unchanged from ae769ebe4c8bad6e22842c492a452e8eb859b875.
SHA256: fd49863e6ff939834351457f00c615178a703b11c5c8ffc9f789426f69cb0f02.

The wrapper, contract tests and example were created in the v8 execution burst. This record establishes source traceability, not contributor ownership or license clearance. Rights/dependency transfer review remains open. Keep this evaluation package private until that evidence and external-release authority are established.
