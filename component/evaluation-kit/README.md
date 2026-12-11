# Private v0.2.0 evaluation kit

This kit demonstrates a local calculation package. It makes no buyer-demand, historical-calibration, regulatory-compliance, competitor-superiority or production-readiness claim. Keep the source and wheel private until the rights review and external-sharing authority are complete.

## One-minute source quickstart

Use Python 3.10 or newer. From `PRL-HQ/components/risk_component`, no installation or third-party runtime package is needed:

```bash
python3 -m prl_risk_component.v2 < examples/v2_custom.json
python3 -m unittest discover -s tests -v
```

The custom example has values 6, 3 and 1 in one caller-supplied valuation unit. Its explicit shocks are −50%, +25% and 0%; the zero cash shock is a caller-selected assumption in this example. Expected results:

| Check | Expected |
|---|---:|
| Starting value | 10 |
| P&L | −2.25 |
| Surviving value | 7.75 |
| HHI | 0.46, subject to binary64 rounding |
| Effective positions | 50/23 ≈ 2.173913 |
| Top-one / top-five weights | 0.6 / 1.0 |
| Sales to reach a 25% non-cash cap | 3.5 of A and 0.5 of B |
| Minimum sale notional | 4 |
| Cash after those sales | 5 |
| HHI after cash aggregation and sales | 0.375 |

`python3 -m prl_risk_component < examples/two_positions.json` still uses the unchanged v1 CLI/engine, returning schema 1.0 / component 0.1.1. The new module must be selected explicitly. Both CLIs accept a single UTF-8 JSON object on stdin, return one JSON line on stdout, and exit 0 for `OK` or 2 for `INVALID_INPUT`.

Python callers can use:

```python
from prl_risk_component import ContractError, analyze_v2
from prl_risk_component.stress import list_presets

# request is an in-memory object satisfying schemas/v2-request.schema.json.
result = analyze_v2(request)
presets = list_presets()  # fresh copies; does not change the built-in assumptions
```

See [methods and contract](METHODS_AND_CONTRACT.md) for supported fields and numeric policy; [input schema](../schemas/v2-request.schema.json) and [CLI response schema](../schemas/v2-response.schema.json) specify object shapes. Cross-record uniqueness, vector coverage, normalization, finite binary64 arithmetic and the CLI byte limit are additionally enforced by code.

## Measured 10,000-position fixture

Run the included benchmark from the component directory:

```bash
python3 evaluation-kit/benchmark.py --positions 10000 --repeats 25 --cli-repeats 5 --memory-repeats 3
```

The recorded run used 10,000 equal positive equity holdings, the illustrative −45% equity shock, all three alerts, and a non-cash cap requiring every position to sell half its value into cash. The benchmark checks independent exact notional and equal-weight formulas and identical output hashes across API/CLI samples.

| Actual local measurement | Samples | Median | p95 / maximum |
|---|---:|---:|---:|
| Pre-parsed Python API latency | 25 | 49.306 ms | 90.376 ms p95 |
| CLI including fresh interpreter, JSON and pipes | 5 | 142.100 ms | 153.199 ms p95 |
| Python tracked peak allocations, parsing through output encoding | 3 | 18,239,012 bytes | 18,239,012 bytes maximum |

The input was 660,212 bytes and output 3,563,366 bytes. Environment: CPython 3.12.16, Linux x86_64. Raw samples, environment and exact source SHA256 hashes are in [benchmark_10000.json](benchmark_10000.json). These are observations on a shared host, not an SLA or cross-platform/competitor comparison. Allocation tracing excludes interpreter/RSS overhead and the pre-existing input byte string; it includes the parsed tree, result and encoded output. Memory runs are separate from latency runs. The 1 MiB limit applies to input, not output.

## Offline wheel recipe

The runtime dependency list is empty. Building a wheel requires an **already available** supported Python packaging environment with setuptools ≥68 and wheel-building support. Build tooling is separate from runtime dependencies. The helper copies source into a disposable directory, runs pip with no index/dependencies/build isolation, checks every wheel source hash and verifies that wheel metadata has no runtime requirements:

```bash
python3 evaluation-kit/build_wheel.py --output dist
```

The helper fixes `SOURCE_DATE_EPOCH=315532800` (1980-01-01 UTC, ZIP's minimum timestamp) and `PYTHONHASHSEED=0`. Only ordinary operating-system path variables are forwarded to the build subprocess. Reproducible bytes require the same source, Python and build-tool versions; a separate receipt compares two actual builds in distinct directories at different wall-clock times.

After that build, evaluate in a clean environment:

```bash
python3 -m venv EVAL_ENV
EVAL_ENV/bin/python -m pip install --no-index --no-deps dist/prl_risk_component-0.2.0-py3-none-any.whl
EVAL_ENV/bin/python -m prl_risk_component.v2 < examples/v2_custom.json
EVAL_ENV/bin/python -m prl_risk_component < examples/two_positions.json
```

On Windows, use `EVAL_ENV\Scripts\python.exe` for the environment interpreter. This is a command-path recipe; the recorded execution was Linux only. No registry publication command is included. The installed wheel also provides `prl-risk` for v1 and `prl-risk-v2` for v2. No API keys, network connection, market data or customer account are used by either engine.

The wheel receipt and source/test receipt are stored alongside this kit after verification. Their recorded commands and hashes identify what was actually exercised. Source changes after a receipt require a new relevant check before that receipt supports them.

## Buyer evaluation decisions

Review [build-versus-license assumptions](BUILD_VS_LICENSE.md), inspect the optimization's narrow scope, reproduce the fixtures, and decide which production requirements are missing for the intended embedding. Historical calibration, correlation/factor risk, liquidity, shorts, leverage, taxes, trading connectivity, tenancy, security certification and commercial/rights clearance are outside the demonstrated package. The component does not calculate VaR/CVaR or independent bets.
