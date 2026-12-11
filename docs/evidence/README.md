# Portfolio Risk Labs 0.3.0 — technical evaluation

This public surface contains the browser sandbox, synthetic fixtures, a standalone Python wheel and selected technical evidence. It does not contain PRL's private operating records, sales pipeline, account credentials, customer records or internal valuation dossier.

## Reproduce the example in about a minute

Use Python 3.10 or later. Download the wheel and its checksum from the portal, then install it into a disposable environment without an index or dependencies:

```bash
python -m venv prl-eval-env
prl-eval-env/bin/python -m pip install --no-index --no-deps ../downloads/prl_risk_component-0.3.0-py3-none-any.whl
prl-eval-env/bin/python -m prl_risk_component.v3 < ../fixtures/household.json
```

Adjust those relative paths to where you saved the files. On Windows the environment interpreter is `prl-eval-env\Scripts\python.exe`; PowerShell can pipe `Get-Content -Raw` of the fixture to the module. The recorded execution evidence is Linux only; Windows instructions are not a claim of an executed Windows acceptance test.

Compare the result with [household-expected.json](../fixtures/household-expected.json). The synthetic example has total value 200, a 25% non-cash ticker cap, required sales of 70 and an exact gain-proxy difference of `31/3`. Its HHI rises from `13/25` to `5/8` because proceeds accumulate in cash. This illustrates why a ticker cap does not itself establish lower overall concentration or risk.

## Contract and numerical scope

The browser uses BigInt integers and reduced rationals to mirror the Python schema 3.0 calculation. See [request schema](../schemas/v3-request.schema.json), [response schema](../schemas/v3-response.schema.json), and [methods](household-methods.md). All numerical inputs are exact decimal strings; numerical output quantities are rational strings, while counts and booleans retain their ordinary JSON types. Displayed dashboard figures are rounded. The downloadable JSON is the exact result.

The browser imposes a 4 MiB input limit, a 128-level JSON nesting limit, and an 8-second worker timeout so an oversized or unusually complex request does not monopolize the page. Counts, decimal precision and rational-complexity limits also apply. Duplicate keys and unsupported fields are rejected. The separate stress overlay uses the disclosed SDK v2 preset assumptions in rational arithmetic; it is explicitly outside the v3 result and is not a binary64 v2-output equivalence claim.

The model simulates fixed-price fractional sales, retains cash in the source account and follows declared lot priorities. It computes no tax bill or tax savings; it cannot verify account classification. It excludes wash-sale/related-party rules, tax rates, jurisdiction, loss limits, fees, slippage, execution restrictions, withdrawals, custody and market-data integration. No live order is generated.

## Evidence and limitations

- [Household benchmark](household-benchmark.json): local 0.3.0 aggregation median 49.178 ms and complete-plan median 85.210 ms for 10,000 lots / 50 accounts / 200 household tickers, with 5,000 sale records. Twenty-five API repetitions each. API timings exclude process startup, JSON and serialization; five CLI repetitions include those costs.
- [Earlier v2 benchmark](v2-benchmark.json): a different 10,000-distinct-position workload, API median 49.306 ms. It is not the household benchmark.
- [Browser parity receipt](browser-parity.json): exact differential comparisons with Python plus independently specified parser and sensitivity checks. This does not prove equality for every possible input.
- [Wheel build evidence](wheel-build.json) and [reproducibility evidence](wheel-reproducibility.json): exact artifact hashes, build input hashes, tool versions and scope. Reproducibility is conditioned on matching inputs and recorded tools.

Both benchmarks are observations on one shared Linux host, not throughput guarantees, independent institutional validation or a production SLA. Effective positions means reciprocal HHI, not independent bets. Technical tests and package checks do not establish ownership clearance, a valuation, buyer acceptance, production readiness or demand.

## Evaluation and licensing

Contact [hello@portfoliorisklabs.com](mailto:hello@portfoliorisklabs.com) with your integration shape and acceptance criteria. The provided demo is an evaluation surface. Publication does not supply an open-source license or grant production or redistribution rights; discuss those rights and terms separately. No purchase, subscription, trading authority or payment is initiated by this page.

The app has no analytics, portfolio upload, account connection or backend calculation request. Ordinary hosting requests may be logged by the hosting provider. Use synthetic data for evaluation.
