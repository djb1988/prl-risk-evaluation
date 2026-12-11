"""Bounded stdin/stdout JSON adapter; no network, shell tools or file writes."""
from __future__ import annotations
import json
import sys
from .contract import ContractError, analyze

MAX_INPUT_BYTES = 1_048_576


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ContractError("Duplicate JSON object key.")
        result[key] = value
    return result


def _constant(_):
    raise ContractError("Nonfinite JSON constants are unsupported.")


def main():
    try:
        raw = sys.stdin.buffer.read(MAX_INPUT_BYTES + 1)
        if len(raw) > MAX_INPUT_BYTES:
            raise ContractError("Request exceeds 1048576 bytes.")
        request = json.loads(raw.decode("utf-8"), object_pairs_hook=_object, parse_constant=_constant)
        result = analyze(request)
        sys.stdout.write(json.dumps({"status": "OK", "result": result}, allow_nan=False, sort_keys=True) + "\n")
        return 0
    except (ValueError, UnicodeDecodeError, RecursionError) as exc:
        sys.stdout.write(json.dumps({"status": "INVALID_INPUT", "error": str(exc)[:250]}, allow_nan=False) + "\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
