"""Versioned audit bundles and anchored inclusion proofs using a specified tree.

This is prl-merkle-sha256-v1, not an RFC-conformance or authenticity claim.
Leaves bind canonical envelopes containing exact original document bytes.
Odd last nodes are promoted unchanged; they are never duplicated.
"""
from __future__ import annotations

import argparse
import base64
import binascii
from datetime import datetime
import hashlib
import hmac
import json
import sys

from .receipt import (EvidenceError, MAX_INPUT_BYTES, TIME, _fields, _hex, _identifier,
                      _utf8, canonical_json_bytes, parse_json)

SCHEMA_VERSION = "2.0"
COMPONENT_VERSION = "0.2.0"
MAX_RECORDS = 1024
MAX_RECORD_BYTES = 262144
MAX_TOTAL_DOCUMENT_BYTES = 8 * 1024 * 1024
DOMAIN = b"PRL-AUDIT-BUNDLE-V1\x00"
HEADER_KEYS = {"schema_version", "component_version", "bundle_type", "canonicalization", "merkle_algorithm",
               "bundle_id", "issued_at", "record_count"}
DOCUMENT_KEYS = {"media_type", "encoding", "byte_length", "raw_sha256", "canonical_sha256", "content_base64"}
BUNDLE_KEYS = HEADER_KEYS | {"records", "tree_sha256", "bundle_sha256"}
PROOF_KEYS = HEADER_KEYS | {"record", "leaf_index", "audit_path", "tree_sha256", "bundle_sha256"}


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _issued(value):
    if type(value) is not str or TIME.fullmatch(value) is None:
        raise EvidenceError("issued_at must be YYYY-MM-DDTHH:MM:SSZ.")
    try:
        datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError as exc:
        raise EvidenceError("issued_at is not a valid UTC calendar time.") from exc


def _header(value):
    header = {key: value[key] for key in HEADER_KEYS}
    expected = {"schema_version": SCHEMA_VERSION, "component_version": COMPONENT_VERSION,
                "bundle_type": "prl-audit-bundle", "canonicalization": "prl-json-v1",
                "merkle_algorithm": "prl-merkle-sha256-v1"}
    if any(header[key] != required for key, required in expected.items()):
        raise EvidenceError("Unsupported bundle version, type or encoding algorithm.")
    _identifier(header["bundle_id"], "bundle_id")
    _issued(header["issued_at"])
    if type(header["record_count"]) is not int or not 1 <= header["record_count"] <= MAX_RECORDS:
        raise EvidenceError("record_count must be an integer in1..1024.")
    return header


def _document(text):
    if type(text) is not str:
        raise EvidenceError("document_json must retain the original UTF-8 text string.")
    raw, _ = _utf8(text, "document", MAX_RECORD_BYTES)
    decoded = parse_json(raw, label="document", limit=MAX_RECORD_BYTES)
    if type(decoded) is not dict:
        raise EvidenceError("Each audit document must be a strict JSON object.")
    return {"media_type": "application/json", "encoding": "base64", "byte_length": len(raw),
            "raw_sha256": _sha(raw), "canonical_sha256": _sha(canonical_json_bytes(decoded)),
            "content_base64": base64.b64encode(raw).decode("ascii")}


def _entry(raw):
    _fields(raw, {"record_id", "document"}, "audit record")
    _identifier(raw["record_id"], "record_id")
    doc = raw["document"]
    _fields(doc, DOCUMENT_KEYS, "document binding")
    _hex(doc["raw_sha256"], "document raw_sha256")
    _hex(doc["canonical_sha256"], "document canonical_sha256")
    encoded = doc["content_base64"]
    if type(encoded) is not str or len(encoded) > 4 * ((MAX_RECORD_BYTES + 2) // 3):
        raise EvidenceError("Document base64 has the wrong type or exceeds its bound.")
    try:
        data = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise EvidenceError("Document base64 is invalid.") from exc
    if base64.b64encode(data).decode("ascii") != encoded:
        raise EvidenceError("Document base64 is not canonical.")
    if type(doc["byte_length"]) is not int or doc["byte_length"] != len(data):
        raise EvidenceError("Document byte_length differs from its actual bytes.")
    _raw, text = _utf8(data, "document", MAX_RECORD_BYTES)
    rebuilt = _document(text)
    if rebuilt != doc:
        raise EvidenceError("Document metadata or digests differ from the original bytes.")
    return {"record_id": raw["record_id"], "document": rebuilt}


def _leaf(entry):
    return hashlib.sha256(b"\x00" + DOMAIN + canonical_json_bytes(entry)).digest()


def _node(left, right):
    return hashlib.sha256(b"\x01" + DOMAIN + left + right).digest()


def _next_level(level):
    return [_node(level[i], level[i + 1]) if i + 1 < len(level) else level[i]
            for i in range(0, len(level), 2)]


def _root(entries):
    level = [_leaf(entry) for entry in entries]
    while len(level) > 1:
        level = _next_level(level)
    return level[0]


def _anchor(header, tree):
    return _sha(b"\x02" + DOMAIN + canonical_json_bytes(header) + tree)


def create_audit_bundle(request):
    """Bind up to1024 strict JSON objects, retaining their exact original bytes."""
    _fields(request, {"schema_version", "bundle_id", "issued_at", "records"}, "bundle request")
    if request["schema_version"] != SCHEMA_VERSION:
        raise EvidenceError("Unsupported schema_version; expected string2.0.")
    _identifier(request["bundle_id"], "bundle_id")
    _issued(request["issued_at"])
    raw_records = request["records"]
    if type(raw_records) is not list or not 1 <= len(raw_records) <= MAX_RECORDS:
        raise EvidenceError("records must contain1..1024 documents.")
    seen, entries, total_bytes = set(), [], 0
    for raw in raw_records:
        _fields(raw, {"record_id", "document_json"}, "bundle record")
        _identifier(raw["record_id"], "record_id")
        if raw["record_id"] in seen:
            raise EvidenceError("Duplicate record_id.")
        seen.add(raw["record_id"])
        document = _document(raw["document_json"])
        total_bytes += document["byte_length"]
        if total_bytes > MAX_TOTAL_DOCUMENT_BYTES:
            raise EvidenceError("Total original document bytes exceed8388608.")
        entries.append({"record_id": raw["record_id"], "document": document})
    entries.sort(key=lambda item: item["record_id"])
    header = {"schema_version": SCHEMA_VERSION, "component_version": COMPONENT_VERSION,
              "bundle_type": "prl-audit-bundle", "canonicalization": "prl-json-v1",
              "merkle_algorithm": "prl-merkle-sha256-v1", "bundle_id": request["bundle_id"],
              "issued_at": request["issued_at"], "record_count": len(entries)}
    tree = _root(entries)
    result = {**header, "records": entries, "tree_sha256": tree.hex(), "bundle_sha256": _anchor(header, tree)}
    canonical_json_bytes(result)  # Bound the complete serialized output as well.
    return result


def _validated_bundle(raw):
    bundle = parse_json(raw, label="bundle")
    _fields(bundle, BUNDLE_KEYS, "bundle")
    header = _header(bundle)
    _hex(bundle["tree_sha256"], "tree_sha256")
    _hex(bundle["bundle_sha256"], "bundle_sha256")
    records = bundle["records"]
    if type(records) is not list or len(records) != header["record_count"]:
        raise EvidenceError("Bundle record_count differs from the actual records.")
    entries, previous, total_bytes = [], None, 0
    for raw_entry in records:
        entry = _entry(raw_entry)
        identity = entry["record_id"]
        if previous is not None and identity <= previous:
            raise EvidenceError("Bundle record IDs must be unique and in canonical sorted order.")
        previous = identity
        total_bytes += entry["document"]["byte_length"]
        if total_bytes > MAX_TOTAL_DOCUMENT_BYTES:
            raise EvidenceError("Total original document bytes exceed8388608.")
        entries.append(entry)
    tree = _root(entries)
    anchor = _anchor(header, tree)
    if not hmac.compare_digest(tree.hex(), bundle["tree_sha256"]):
        raise EvidenceError("Merkle tree root differs from the bound records.")
    if not hmac.compare_digest(anchor, bundle["bundle_sha256"]):
        raise EvidenceError("Bundle anchor differs from the header and tree.")
    return bundle, header, entries, tree, anchor


def verify_audit_bundle(bundle_json, *, expected_bundle_sha256):
    """Require a separately retained expected anchor; its provenance is caller-owned."""
    _hex(expected_bundle_sha256, "expected_bundle_sha256")
    errors, computed = [], None
    try:
        _bundle, _header_value, _entries, _tree, computed = _validated_bundle(bundle_json)
        if not hmac.compare_digest(computed, expected_bundle_sha256):
            errors.append("Bundle differs from the caller-supplied expected anchor.")
    except EvidenceError as exc:
        errors.append(str(exc)[:250])
    return {"schema_version": SCHEMA_VERSION, "component_version": COMPONENT_VERSION, "valid": not errors,
            "status": "MATCHES_CALLER_ANCHOR" if not errors else "VERIFICATION_FAILED",
            "computed_bundle_sha256": computed, "errors": errors,
            "assurance": "INTEGRITY_ONLY_CALLER_ANCHOR_NOT_AUTHENTICATION"}


def generate_inclusion_proof(bundle_json, record_id):
    """Create a logarithmic sibling path from a structurally valid complete bundle."""
    _identifier(record_id, "record_id")
    bundle, header, entries, tree, anchor = _validated_bundle(bundle_json)
    indices = [i for i, item in enumerate(entries) if item["record_id"] == record_id]
    if not indices:
        raise EvidenceError("Requested record_id is absent from the bundle.")
    index = original_index = indices[0]
    level, path = [_leaf(entry) for entry in entries], []
    while len(level) > 1:
        if index % 2:
            path.append({"side": "left", "sha256": level[index - 1].hex()})
        elif index + 1 < len(level):
            path.append({"side": "right", "sha256": level[index + 1].hex()})
        level = _next_level(level)
        index //= 2
    return {**header, "record": entries[original_index], "leaf_index": original_index, "audit_path": path,
            "tree_sha256": tree.hex(), "bundle_sha256": anchor}


def _validated_proof(raw):
    proof = parse_json(raw, label="inclusion proof")
    _fields(proof, PROOF_KEYS, "inclusion proof")
    header = _header(proof)
    entry = _entry(proof["record"])
    index = proof["leaf_index"]
    count = header["record_count"]
    if type(index) is not int or not 0 <= index < count:
        raise EvidenceError("leaf_index is outside the declared tree.")
    path = proof["audit_path"]
    if type(path) is not list or len(path) > 10:
        raise EvidenceError("audit_path must be a bounded sibling list.")
    _hex(proof["tree_sha256"], "tree_sha256")
    _hex(proof["bundle_sha256"], "bundle_sha256")
    value, cursor = _leaf(entry), 0
    while count > 1:
        side = "left" if index % 2 else "right" if index + 1 < count else None
        if side is not None:
            if cursor >= len(path):
                raise EvidenceError("Missing required sibling hash.")
            sibling = path[cursor]
            _fields(sibling, {"side", "sha256"}, "sibling")
            if sibling["side"] != side:
                raise EvidenceError("Sibling orientation disagrees with leaf_index and tree size.")
            _hex(sibling["sha256"], "sibling sha256")
            raw_sibling = bytes.fromhex(sibling["sha256"])
            value = _node(raw_sibling, value) if side == "left" else _node(value, raw_sibling)
            cursor += 1
        index //= 2
        count = (count + 1) // 2
    if cursor != len(path):
        raise EvidenceError("Unexpected extra sibling hash.")
    computed = _anchor(header, value)
    if not hmac.compare_digest(value.hex(), proof["tree_sha256"]):
        raise EvidenceError("Inclusion path does not produce the declared tree root.")
    if not hmac.compare_digest(computed, proof["bundle_sha256"]):
        raise EvidenceError("Inclusion proof header/tree does not produce its declared anchor.")
    return computed


def verify_inclusion_proof(proof_json, *, expected_bundle_sha256):
    _hex(expected_bundle_sha256, "expected_bundle_sha256")
    errors, computed = [], None
    try:
        computed = _validated_proof(proof_json)
        if not hmac.compare_digest(computed, expected_bundle_sha256):
            errors.append("Inclusion proof differs from the caller-supplied expected bundle anchor.")
    except EvidenceError as exc:
        errors.append(str(exc)[:250])
    return {"schema_version": SCHEMA_VERSION, "component_version": COMPONENT_VERSION, "valid": not errors,
            "status": "MATCHES_CALLER_ANCHOR" if not errors else "VERIFICATION_FAILED",
            "computed_bundle_sha256": computed, "errors": errors,
            "assurance": "INTEGRITY_ONLY_CALLER_ANCHOR_NOT_AUTHENTICATION"}


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise EvidenceError(message)


def main(argv=None):
    parser = Parser(description=__doc__)
    sub = parser.add_subparsers(dest="operation", required=True, parser_class=Parser)
    sub.add_parser("generate", help="Bind original strict JSON object documents")
    proof_parser = sub.add_parser("proof", help="Extract one inclusion proof from a complete bundle")
    proof_parser.add_argument("--record-id", required=True)
    for name in ("verify", "verify-proof"):
        verify_parser = sub.add_parser(name, help="Verify against a separately retained bundle anchor")
        verify_parser.add_argument("--expected-bundle-sha256", required=True)
    try:
        args = parser.parse_args(argv)
        raw = sys.stdin.buffer.read(MAX_INPUT_BYTES + 1)
        if len(raw) > MAX_INPUT_BYTES:
            raise EvidenceError("Input exceeds16777216 bytes.")
        if args.operation == "generate":
            result = create_audit_bundle(parse_json(raw))
        elif args.operation == "proof":
            result = generate_inclusion_proof(raw, args.record_id)
        elif args.operation == "verify":
            result = verify_audit_bundle(raw, expected_bundle_sha256=args.expected_bundle_sha256)
        else:
            result = verify_inclusion_proof(raw, expected_bundle_sha256=args.expected_bundle_sha256)
        sys.stdout.buffer.write(canonical_json_bytes(result) + (b"\n" if args.operation.startswith("verify") else b""))
        return 0 if result.get("valid", True) else 1
    except (EvidenceError, UnicodeError, RecursionError, OverflowError) as exc:
        print(json.dumps({"status": "INVALID_INPUT", "error": str(exc)[:250]}, ensure_ascii=True, allow_nan=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
