# Portfolio Risk Labs — risk and evidence evaluation

Evaluate a small, deterministic portfolio calculation: household aggregation, exact concentration metrics and lot-aware cap-sale simulation.

- **Interactive sandbox:** https://djb1988.github.io/prl-risk-evaluation/
- [Technical evaluation and offline quickstart](docs/evidence/README.md)
- [Household methods and limits](docs/evidence/household-methods.md)
- [Python wheel](docs/downloads/prl_risk_component-0.3.0-py3-none-any.whl) · [SHA-256](docs/downloads/SHA256SUMS.txt)
- [Request schema](docs/schemas/v3-request.schema.json) · [Response schema](docs/schemas/v3-response.schema.json)

The browser calculations run locally without a portfolio upload or account connection. Synthetic fixtures are supplied. The component has no third-party runtime dependencies. From `component`, run `python -m unittest discover -s tests -v` to exercise the component tests, or `python -m prl_risk_component.v3 < examples/v3_household.json` to reproduce the example. Python 3.10+ is declared; the recorded runtime is CPython 3.12.16 on Linux.

All account categories and holding periods are caller declarations. This is a fixed-price fractional-sale model, not a tax optimizer, tax bill, investment recommendation or executable order. Cash concentration can rise after satisfying a non-cash ticker cap. Benchmark measurements describe one synthetic local workload; they are not an SLA or independent financial validation.

This repository contains only the technical evaluation surface and component source. No open-source license is supplied by this publication. Contact **hello@portfoliorisklabs.com** to discuss production, redistribution, OEM evaluation or licensing terms. No commercial demand, valuation or ownership clearance is established by a public artifact.

## Product and scoped-work options

[Proposed commercial options](https://djb1988.github.io/prl-risk-evaluation/commercial-options.html) cover evaluation, OEM licensing, integration projects and a nonexclusive internal component-source license. Prices are nonbinding and subject to scope, capacity, rights review and a written agreement.

## Evidence component 0.1.0

The [separate evidence package](evidence-component/README.md) binds original JSON documents and declared record metadata to reproducible SHA-256 fingerprints. [Download its wheel](docs/downloads/prl_fiduciary_evidence-0.1.0-py3-none-any.whl). It verifies internal consistency and equality to a caller-retained fingerprint, not author authenticity, trusted time, legal compliance or suitability. An attacker can regenerate an unanchored record. The browser demonstrates alteration detection with a retained reference and an optional exact serialized-byte check.

## Build-versus-buy calculator

The browser cost model uses exact integer cents and an explicit annual-renewal cash schedule. All initial inputs are editable hypothetical assumptions; none is a PRL quote or a savings forecast. Both buying-favored and building-favored examples are supplied. No hosted API, trading connection or account access is introduced.
