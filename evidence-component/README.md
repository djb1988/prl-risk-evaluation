# PRL Fiduciary Evidence 0.1.0

A standalone Python package that records exact caller-supplied policy, risk-request and risk-response JSON bytes in a deterministic SHA-256 evidence record. It has no third-party runtime dependencies, no network calls and no automatic file writes. The CLI reads standard input and writes JSON to standard output.

**The product supplies data-integrity checks only.** It does not certify SEC Regulation Best Interest compliance, fiduciary suitability, legal approval, calculation correctness, authenticity, identity, trusted time or an immutable archive. The API names `generate_suitability_receipt` and `verify_suitability_receipt` do not confer those assurances. A person who can replace an unanchored record can also recompute its hashes. Strong verification requires an expected digest retained independently under a trust arrangement chosen by the caller.

## Quickstart

From this component directory, using Python 3.10 or later:

```bash
python -m unittest discover -s tests -v
python -m prl_fiduciary_evidence generate < examples/generate_record.json > receipt.json
python -m prl_fiduciary_evidence verify < receipt.json
```

The last command reports `SELF_CONSISTENT_UNANCHORED`. That means the record and its bindings agree with each other; it does not authenticate who created it or prove that the enclosed assessment is true.

To compare with a digest already retained independently:

```bash
python -m prl_fiduciary_evidence verify --require-anchor --expected-sha256 TRUSTED_CANONICAL_DIGEST < receipt.json
python -m prl_fiduciary_evidence verify --require-anchor --expected-raw-sha256 TRUSTED_RAW_FILE_DIGEST < receipt.json
```

Replace each placeholder with the appropriate lowercase 64-character SHA-256 hex digest from that separate reference. Do not extract a hash from the potentially changed receipt at verification time and call it an independent anchor. The component checks equality with a caller-supplied anchor; it cannot establish how that anchor was obtained or protected.

Generation emits the canonical receipt bytes without a final newline. Verification emits one JSON verdict followed by a newline. Exit codes are 0 for successful generation or verification, 1 for a failed receipt verification, and 2 for an invalid generation request, invalid CLI option/anchor or exceeded input limit. Contract failures produce JSON on stdout and empty stderr. No output is an executable trade or a policy approval.

## Python API

```python
from prl_fiduciary_evidence import (
    canonical_json_bytes,
    generate_suitability_receipt,
    verify_suitability_receipt,
)

receipt = generate_suitability_receipt(record)
receipt_bytes = canonical_json_bytes(receipt)
result = verify_suitability_receipt(
    receipt_bytes,
    expected_sha256=independently_retained_digest,
    require_anchor=True,
)
```

`generate_suitability_receipt(record)` accepts exactly these fields:

| Field | Contract |
|---|---|
| `schema_version` | String `1.0` |
| `record_id`, `actor_id` | Caller-declared ASCII identifiers matching `[A-Za-z0-9][A-Za-z0-9._:-]{0,127}` |
| `issued_at` | Caller-supplied valid UTC calendar time, exactly `YYYY-MM-DDTHH:MM:SSZ`; no fractional or leap seconds |
| `policy_json` | Original UTF-8 JSON text, at most 64 KiB |
| `risk_request_json` | Original UTF-8 risk request text, at most 4 MiB |
| `risk_response_json` | Original UTF-8 risk response text, at most 4 MiB |

The three document fields are strings containing the original JSON text, not already-parsed objects. This preserves whitespace, escape spelling, key order and newline bytes. UTF-8 is required; there is no replacement decoding or Unicode normalization.

The policy document has exactly `policy_id`, `policy_version`, `scope` and `thresholds`. The version is nonblank text of at most 32 Unicode code points; scope is nonblank text of at most 1,000. Thresholds contain 1–64 identifier keys with signed plain decimal string values, up to 18 integer and 8 fractional digits. The required `max_non_cash_weight` threshold is nonnegative and lies in `[0,1]`.

This version accepts the explicit risk schema `3.0` request and its `OK` response envelope identifying engine `0.3.0` and `exact_decimal_input_rational_output`. It checks policy/request/response cap equality and account/lot-count correspondence, plus bounded request/lot shapes and decimal values. The request supports 1–1,000 accounts and at most 10,000 lots. Response caps must be canonical reduced rational strings within 8,192 numerator/denominator bits.

These checks are deliberately limited: **the package does not rerun the risk engine, validate every response leaf, validate account classifications or execute the caller's policy**. Other response metadata, including caller-added assumptions, is bound as data without endorsement. The returned constants remain `policy_decision: NOT_EVALUATED` and `assurance: INTEGRITY_ONLY_UNAUTHENTICATED`.

## Two distinct kinds of byte binding

Each embedded document includes its base64-encoded original bytes, exact byte length, a SHA-256 of those bytes and a SHA-256 of its parsed canonical JSON. Base64 is an encoding, not encryption; the full original documents are recoverable from the receipt. Handle the receipt with the same privacy controls as its source documents. Public fixtures contain synthetic data only.

The receipt's `sha256` is computed over canonical UTF-8 for the complete receipt with only the top-level `sha256` field omitted. It therefore binds the record ID, asserted actor and timestamp, engine identity, assurance constants and every document binding.

| Change | Document canonical digest | Complete canonical receipt digest | Exact raw receipt digest |
|---|---|---|---|
| Change an original document's whitespace or escape spelling | May remain equal | Changes because original document bytes are embedded | Changes |
| Change holdings, a cap, an assumption or caller timestamp | Changes when semantic document data changes | Changes | Changes |
| Reformat only the outer receipt JSON | Unchanged | Unchanged | Changes |
| Attacker changes data and recomputes every enclosed hash | Internally consistent again | New digest; a retained original anchor rejects it | New digest; a retained original anchor rejects it |

`expected_sha256` checks the canonical receipt digest, including all original embedded document bytes. `expected_raw_sha256` checks the actual bytes passed to verification, including outer whitespace, key order and final newlines. Both may be supplied. `require_anchor=True` fails when neither is supplied. A successful anchored result is named `MATCHES_CALLER_ANCHOR`, not authenticated or legally approved.

SHA-256 offers cryptographic change detection subject to its collision assumptions, not an absolute mathematical guarantee against every possible collision. The tests independently perturb every byte position in the original sample documents and exercise changes across serialized-receipt segments. Unanchored replacement remains possible by design and is tested explicitly.

## Canonical encoding and bounds

`prl-json-v1` uses UTF-8, object keys sorted by Unicode code point, comma/colon separators, no whitespace or final newline, and JSON string escaping without ASCII-only conversion. Strings and keys are not normalized. This is a documented restricted encoding, not a claim of RFC 8785 conformance.

- JSON integer tokens must be within ±9,007,199,254,740,991. The lexical token `-0`, fractional/exponent number tokens and nonfinite values are rejected. Exact decimal and rational financial values remain strings, as in the v3 risk contract.
- Boolean values and null remain distinct JSON types; booleans cannot satisfy integer count fields.
- Duplicate decoded keys, lone Unicode surrogates, invalid UTF-8, BOM-prefixed JSON, trailing documents and noncanonical base64 are rejected.
- Maximum JSON depth is 64, with root depth 0. Object keys and values are counted as child nodes. The maximum is 300,000 nodes per parsed/canonicalized tree.
- CLI input, serialized receipts and canonical output are each bounded to 16 MiB. Original document limits are enforced independently.

The JSON schemas in `schemas/` describe structural fields. Runtime parsing supplies the additional lexical numeric, duplicate-key, Unicode, exact-byte, depth, node and cross-document checks that a schema applied after permissive JSON parsing cannot establish.

## Build and evaluation

The self-contained offline build recipe and acceptance instructions are in [evaluation-kit/README.md](evaluation-kit/README.md). Builds use a fixed ZIP epoch, fixed Python hash seed, a disposable source copy and a manifest binding the actual runtime inputs, pyproject, recipe, Python and build-tool versions. The wheel has zero third-party runtime requirements. Build tooling is separate from runtime dependencies.

The public examples include the full synthetic risk-v3 household sample and a byte-exact generated receipt. They demonstrate protocol interoperability; they are not evidence of customer adoption, regulatory acceptance, signed ownership or a production deployment.
