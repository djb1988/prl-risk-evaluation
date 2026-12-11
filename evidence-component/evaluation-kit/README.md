# Offline build and evaluation

This package is a bounded integrity-record component. Its API and exclusions are documented in the component README. No runtime network, paid service or third-party dependency is required.

## Build reproducibly

Use preinstalled Python, pip, setuptools and wheel. The verified recipe does not download build tools or dependencies:

```bash
python evaluation-kit/build_wheel.py --output /tmp/evidence-wheel-a
python evaluation-kit/build_wheel.py --output /tmp/evidence-wheel-b
```

Each run stages a disposable source copy and invokes isolated pip with `--no-index --no-deps --no-build-isolation --no-cache-dir`. The recipe sets `SOURCE_DATE_EPOCH=315532800` (1980-01-01, the minimum ZIP timestamp) and `PYTHONHASHSEED=0`. It forwards only ordinary OS path/temp variables. It verifies the staged input hashes, built version, absence of runtime requirements and packaged runtime bytes.

Compare the actual wheel bytes or SHA-256 values from both runs. Reproducibility is scoped to matching source, recipe, Python and build-tool versions; it does not assert identical wheels across arbitrary toolchains. Each returned build manifest includes those inputs and a canonical JSON SHA-256. The metadata includes `pyproject.toml`, so a description or entry-point edit requires a new build receipt.

## Install into a fresh environment

```bash
python -m venv /tmp/prl-evidence-evaluation
/tmp/prl-evidence-evaluation/bin/python -m pip --isolated --disable-pip-version-check install --no-index --no-deps /tmp/evidence-wheel-a/prl_fiduciary_evidence-0.1.0-py3-none-any.whl
```

Run the installed interpreter with `-I` from a directory outside the checkout and confirm the package path is inside that environment. Exercise generation, unanchored verification, both independent-anchor modes, raw whitespace changes and an attacker-recomputed replacement. Run the installed console entry point `prl-fiduciary-evidence` with the public examples. Confirm exit codes, empty stderr for contract outcomes and zero `Requires-Dist` entries. Do not let a source-directory import mask an incomplete wheel.

## Interpretation and operational limits

The package validates bounded protocol structure and specific cap/count bindings; it does not recalculate the risk result or execute a suitability policy. Actor IDs and timestamps are assertions supplied by the caller. The receipt embeds the original documents unencrypted. Retention, identity verification, signatures, independent digest protection, access control and any legal/compliance assessment belong to the integrating system.

When evaluating build versus buy, separately measure integration time, review effort, operational maintenance and the trust/retention controls your organization still needs. No customer ROI, cost savings, legal readiness or regulatory exam outcome has been measured by these synthetic protocol tests.
