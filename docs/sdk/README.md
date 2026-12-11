# Local integration examples and measured synthetic benchmarks

This kit demonstrates the three versioned components through **six executed examples**: three Python SDK calls, Node, TypeScript, and a local FastAPI/ASGI adapter. A seventh Go example is supplied with its execution gap recorded. Every executed component call used the accepted wheels installed into a new virtual environment, with package downloads disabled and no source checkout on the import path.

The examples use fixed synthetic data. They do not start a hosted service, contact a market-data provider, authenticate a customer account, make trades, transfer money, send outreach, or spend API tokens.

## Component and interface versions

| Distribution | Installed version | New interface | Input ownership |
|---|---:|---|---|
| `prl-risk-component` | 0.4.0 | `analyze_v4`, schema `4.0` | Caller supplies positions, exact positive FX quotes, timestamps, classifications and caps |
| `prl-treasury-concentration` | 0.1.0 | `analyze`, schema `1.0` | Caller supplies positive gross exposures, counterparty/group relationships and complete configured limits |
| `prl-fiduciary-evidence` | 0.2.0 | Batch API, schema `2.0` | Caller supplies original JSON documents and separately retains a trusted bundle anchor |

The older risk interfaces and original single-receipt evidence interface remain separate and available in their distributions. Selecting a new distribution version does not silently convert an older request into a different schema.

The components themselves have **no third-party runtime dependencies**. Optional example and development environments are separate: the FastAPI illustration uses FastAPI and HTTPX, the chart renderer uses matplotlib, and Node/Go examples require the corresponding language runtime. The verifier does not install these optional development dependencies.

## What was actually executed

| Example | Purpose | Recorded result |
|---|---|---|
| [Python risk](python/risk_v4.py) | FX normalization, exact HHI, full fixture comparison, missing-rate rejection | PASS |
| [Python treasury](python/treasury_v1.py) | Counterparty/group limits, exact total and independent excess, missing-limit rejection | PASS |
| [Python batch evidence](python/evidence_batch.py) | Deterministic bundle, inclusion proof, fixed trusted anchor and wrong-anchor rejection | PASS |
| [Node risk subprocess](node/risk_v4.mjs) | Fixed local executable/module, input/output/time bounds, exact response comparison | PASS |
| [TypeScript treasury subprocess](typescript/treasury_v1.ts) | Consumed-field runtime checks, typed exact strings, complete fixture comparison | PASS under Node 24 native type stripping |
| [FastAPI local adapter](fastapi/app.py) | Raw request forwarding and HTTP failure mapping around an installed-wheel child process | PASS for eight local ASGI checks |
| [Go treasury subprocess](go/treasury/main.go) | Standard-library local process transport and full fixture comparison | **UNEXECUTED: Go language toolchain unavailable** |

The recorded environment had CPython 3.12.16 and Node 24.22.3. Native TypeScript execution was verified; **static TypeScript typechecking was not performed**, because no TypeScript compiler was installed. The available command named `go` did not identify as the Go programming language compiler. The Go source therefore has no compile or runtime acceptance claim here.

The exact installation identities, results, module-location checks and source hashes are in [verification/acceptance.json](verification/acceptance.json). Wheel filenames and SHA-256 values are in [verification/wheels.json](verification/wheels.json). The fixtures are byte copies of the component examples; their hashes and source roles are recorded in [fixtures/MANIFEST.json](fixtures/MANIFEST.json).

## Reproduce the accepted execution

From the public evaluation repository, change into `docs/sdk/` and run the following. The accepted wheel downloads are in the adjacent `docs/downloads/` directory. Python creates a temporary virtual environment, installs only these local wheels using `--no-index --no-deps`, checks the installed module locations, runs the available examples, and writes the verification receipt and benchmark evidence.

```bash
python verify_examples.py \
  --wheel ../downloads/prl_risk_component-0.4.0-py3-none-any.whl \
  --wheel ../downloads/prl_treasury_concentration-0.1.0-py3-none-any.whl \
  --wheel ../downloads/prl_fiduciary_evidence-0.2.0-py3-none-any.whl
```

This command expects matplotlib in the invoking development Python to render the SVG. FastAPI and HTTPX are optional for the adapter check; missing environments are recorded as unexecuted. A real Go compiler, if present, is invoked with remote module lookup disabled. At least five examples must execute successfully for this verifier's overall PASS; a supplied but unexecuted source file does not count.

To run individual examples in an existing environment containing the wheels:

```bash
python -m venv .venv
.venv/bin/python -m pip install --no-index --no-deps \
  ../downloads/prl_risk_component-0.4.0-py3-none-any.whl \
  ../downloads/prl_treasury_concentration-0.1.0-py3-none-any.whl \
  ../downloads/prl_fiduciary_evidence-0.2.0-py3-none-any.whl
export PRL_PYTHON="$PWD/.venv/bin/python"
"$PRL_PYTHON" -I -B python/risk_v4.py
"$PRL_PYTHON" -I -B python/treasury_v1.py
"$PRL_PYTHON" -I -B python/evidence_batch.py
node node/risk_v4.mjs
node typescript/treasury_v1.ts
python fastapi/check_adapter.py
```

`PRL_PYTHON` is operator configuration, not a field accepted from an HTTP request. Node 24 is required for the shown direct `.ts` command. A separately configured TypeScript compiler can be used in another development environment, but that workflow is outside the recorded verification.

With a genuine Go 1.20+ toolchain, the supplied example can be reviewed and tested from this directory using:

```bash
go run ./go/treasury/main.go
```

No Go execution result is implied by that command being documented.

## Exact numbers and input boundaries

Amounts, prices, rates, weights and rational results remain strings. For example, the risk fixture returns total `323`, HHI `50489/104329`, and independent TECH-sector excess `93/2`. The treasury fixture returns total `450`, BANK_A excess `40`, and GROUP_A excess `30`. The counterparty and group amounts overlap; adding them does not produce a valid movement plan.

The examples compare the entire expected response, not only a convenient headline value. A UI may add a rounded display, but its display conversion should not be fed back into a calculation. Input currency codes and relationships are caller declarations; a syntactically valid code, named bank, or declared FX quote is not independently verified market or legal evidence.

The FastAPI adapter forwards the original bytes to the CLI so duplicate JSON keys are still visible to the component parser. It requires JSON content type, limits input to 4 MiB, bounds child output and elapsed time, and allows at most four active child computations in that process. Component input rejection maps to HTTP 400, an oversized body to 413, a non-JSON content type to 415, and timeout/unavailable/malformed backend results to 503. A successful response requires the selected schema and component version.

The adapter checks use an in-process HTTPX ASGI transport. No listening port or remotely reachable endpoint was created. Authentication, tenant separation, retention, request logging, deployment, rate limits across workers, and production operations require separate implementation and review before public exposure.

## Evidence anchors

The batch example uses a fixed, separately recorded anchor for the synthetic fixture:

```text
69959d25712bc65ed0dde97688d0226a6b2011661cb3c2b44903ed86a042d3d3
```

For real verification, the trusted anchor must come from a retained source outside the incoming bundle/proof. Reading an anchor from an untrusted bundle and immediately treating it as trusted would defeat that boundary. These checks establish integrity relative to the supplied anchor; they do not establish who created the underlying financial assertion or whether it is correct.

## Measured benchmarks

![Installed API and CLI latency on fixed synthetic fixtures](benchmarks/synthetic_latency.svg)

The benchmark contains **375 raw measured samples** across six series: 100 loaded-Python-API calls and 25 CLI processes for each of the three fixtures. Twenty API warmups and three CLI warmups per fixture are excluded from the timing summaries. Every warmup and measured result was compared with the full golden response outside the timed interval: 444 correctness comparisons in total.

| Series | Timing starts and ends | Excluded |
|---|---|---|
| Python API | Already loaded request object through returned Python object | Request JSON decoding, output JSON serialization, Python startup, network and wrapper checks |
| Python CLI | Starting a child process through process exit and captured pipes | Subsequent golden-response comparison; there is no network hop |

CLI measurements include interpreter startup, input validation/parsing, calculation, output serialization and process/pipe overhead. They therefore answer a different integration question from API timings. Neither measures a deployed HTTP service.

The risk workload contains two accounts, four positions and three currency quotes. The treasury workload contains four exposures, three counterparties, two groups and three quotes. The evidence workload contains three small audit records. These small fixed cases do not establish scaling, maximum-size behavior, worst-case latency or a production SLA.

The recorded machine reported Linux x86-64, an Intel Xeon Platinum 8573C model and nine OS-visible CPUs. Actual CPU allocation was not measured, and contention in the shared execution environment was uncontrolled. All series ran sequentially. Different workloads, machines, Python builds or concurrent load can change every timing.

The chart uses a logarithmic horizontal axis and shows median and nearest-rank p95. Inspect the evidence before interpreting it:

- [Raw CSV samples](benchmarks/synthetic_latency.csv)
- [JSON samples, summaries, environment, workload and wheel identities](benchmarks/synthetic_latency.json)
- [Standalone SVG chart](benchmarks/synthetic_latency.svg)
- [Measurement program](benchmark.py) and [chart renderer](render_benchmark.py)

These are local synthetic measurements. They make no comparative vendor-performance, pricing, financial, regulatory, customer-demand or company-valuation claim.
