"""Bounded stdin/stdout JSON adapter with no network or file mutations."""
import json
import sys

from .checker import TreasuryError, MAX_INPUT_BYTES, analyze


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise TreasuryError("Duplicate JSON object key.")
        result[key] = value
    return result


def _constant(_value):
    raise TreasuryError("Nonfinite JSON constants are unsupported.")


def main():
    try:
        raw = sys.stdin.buffer.read(MAX_INPUT_BYTES + 1)
        if len(raw) > MAX_INPUT_BYTES:
            raise TreasuryError("Request exceeds4194304 bytes.")
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_object, parse_constant=_constant)
        print(json.dumps({"status": "OK", "result": analyze(data)}, allow_nan=False, sort_keys=True))
        return 0
    except (ValueError, UnicodeError, RecursionError, OverflowError) as exc:
        print(json.dumps({"status": "INVALID_INPUT", "error": str(exc)[:250]}, allow_nan=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
