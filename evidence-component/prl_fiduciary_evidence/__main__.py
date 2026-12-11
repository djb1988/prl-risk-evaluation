"""Explicit generate/verify CLI; stdout JSON, no file or network mutation."""
from __future__ import annotations

import argparse
import json
import sys

from .receipt import (
    EvidenceError, MAX_INPUT_BYTES, canonical_json_bytes, generate_suitability_receipt,
    parse_json, verify_suitability_receipt,
)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise EvidenceError(message)


def main(argv=None):
    parser = Parser(description=__doc__)
    sub = parser.add_subparsers(dest="operation", required=True, parser_class=Parser)
    sub.add_parser("generate", help="Bind a versioned record; emit canonical receipt bytes without a newline")
    verify = sub.add_parser("verify", help="Check the exact receipt input bytes and optional external expected digests")
    verify.add_argument("--expected-sha256")
    verify.add_argument("--expected-raw-sha256")
    verify.add_argument("--require-anchor", action="store_true")
    try:
        args = parser.parse_args(argv)
        raw = sys.stdin.buffer.read(MAX_INPUT_BYTES + 1)
        if len(raw) > MAX_INPUT_BYTES:
            raise EvidenceError("Input exceeds 16777216 bytes.")
        if args.operation == "generate":
            result = generate_suitability_receipt(parse_json(raw))
            sys.stdout.buffer.write(canonical_json_bytes(result))
            return 0
        result = verify_suitability_receipt(raw, expected_sha256=args.expected_sha256,
                    expected_raw_sha256=args.expected_raw_sha256, require_anchor=args.require_anchor)
        sys.stdout.buffer.write(canonical_json_bytes(result) + b"\n")
        return 0 if result["valid"] else 1
    except (EvidenceError, UnicodeError, RecursionError, OverflowError) as exc:
        print(json.dumps({"status": "INVALID_INPUT", "error": str(exc)[:250]}, ensure_ascii=True, allow_nan=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
