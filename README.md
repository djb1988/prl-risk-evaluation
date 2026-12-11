# Portfolio Risk Labs — risk, treasury and evidence evaluation

Three small Python components expose deterministic calculations through versioned JSON, Python and command-line interfaces. Each component has no third-party runtime dependencies. The optional integration examples use separately documented development frameworks.

| Component | Distribution | New interface | Evaluate |
|---|---|---|---|
| Risk | 0.4.0 | Schema 4.0; caller-supplied FX normalization, household concentration, sector and asset-class cap scenarios | [Source and contract](component/README.md) · [Wheel](docs/downloads/prl_risk_component-0.4.0-py3-none-any.whl) |
| Treasury concentration | 0.1.0 | Schema 1.0; counterparty and group gross exposure, complete configured limit checks | [Source and contract](treasury-component/README.md) · [Wheel](docs/downloads/prl_treasury_concentration-0.1.0-py3-none-any.whl) |
| Evidence | 0.2.0 | Batch schema 2.0; deterministic manifests and per-record inclusion proofs verified against a retained trusted anchor | [Source and contract](evidence-component/README.md) · [Wheel](docs/downloads/prl_fiduciary_evidence-0.2.0-py3-none-any.whl) |

- [Live browser evaluation](https://djb1988.github.io/prl-risk-evaluation/) preserves the risk schema 3.0 and original single-receipt demonstrations.
- [Integration overview](https://djb1988.github.io/prl-risk-evaluation/integrations.html) links the new downloads, examples and measured benchmarks.
- [Six executed integration examples](docs/sdk/README.md) cover Python, Node, native TypeScript execution and a local FastAPI/ASGI adapter. A supplied Go source example is explicitly unexecuted in the recorded environment; static TypeScript typechecking is also unverified.
- [SHA-256 checksums](docs/downloads/SHA256SUMS.txt) cover the three new wheels and both preserved older downloads.
- [Proposed commercial options](https://djb1988.github.io/prl-risk-evaluation/commercial-options.html) describe bounded pilots, component licensing and scoped work.

## Reproduce a calculation

Install a local wheel without dependency downloads, then feed the selected synthetic JSON fixture to its explicitly versioned interface:

```bash
python -m pip install --no-index --no-deps docs/downloads/prl_risk_component-0.4.0-py3-none-any.whl
python -m prl_risk_component.v4 < component/examples/v4_multicurrency.json
```

The [SDK instructions](docs/sdk/README.md) install all three wheels into an isolated environment, compare entire outputs with recorded fixtures, and document the additional dependencies for the optional ASGI example and chart renderer.

## Evidence and limits

The recorded installed-wheel acceptance totals **241 test methods and 566 subtests**, with no failures, errors, skips or expected failures. Each wheel was built twice with identical bytes under the recorded toolchain. The technical receipts retain exact source, wheel and build-recipe hashes:

- [Risk 0.4.0 acceptance](docs/evidence/prl_risk_component-0.4.0.json)
- [Treasury 0.1.0 acceptance](docs/evidence/prl_treasury_concentration-0.1.0.json)
- [Evidence 0.2.0 acceptance](docs/evidence/prl_fiduciary_evidence-0.2.0.json)
- [Integration acceptance](docs/sdk/verification/acceptance.json)
- [Measured benchmark chart](docs/sdk/benchmarks/synthetic_latency.svg), [raw samples](docs/sdk/benchmarks/synthetic_latency.csv) and [methods](docs/sdk/README.md#measured-benchmarks)

Benchmark observations describe small fixed synthetic workloads in one recorded environment. API measurements exclude process startup and JSON conversion; CLI measurements include those costs. These are separate measurements, with no deployed-service latency or uptime claim.

FX quotes, timestamps, classifications, bank/group relationships and limits are supplied by the caller. Independent cap excesses can overlap and must not be added into an aggregate trading or cash-movement plan. The components do not independently verify market prices, creditworthiness, deposit coverage, tax treatment or regulatory compliance. Evidence verification establishes integrity relative to a retained anchor; it does not authenticate an author or establish the truth of an underlying assertion.

## Compatibility

The risk distribution preserves the earlier v1/v2/v3 APIs and the evidence distribution preserves its original single-receipt API. A distribution upgrade does not silently translate an old input schema. The [risk 0.3.0 wheel](docs/downloads/prl_risk_component-0.3.0-py3-none-any.whl) and [evidence 0.1.0 wheel](docs/downloads/prl_fiduciary_evidence-0.1.0-py3-none-any.whl) remain available with their historical hashes.

Publication supplies an evaluation surface, not an open-source license, warranty, investment recommendation or ownership-clearance opinion. Production and redistribution rights require an appropriate written agreement. Contact **hello@portfoliorisklabs.com** with one supported input shape and an expected result to discuss an evaluation.
