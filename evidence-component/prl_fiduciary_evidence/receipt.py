"""Versioned, bounded SHA-256 records with exact UTF-8 document-byte binding.

prl-json-v1 is deliberately narrower than general JSON: no fractional/exponent
number tokens, negative integer zero, nonfinite values, duplicate keys or lone
Unicode surrogates. Integers are limited to the JavaScript-safe range. Object
keys sort by Unicode code point; strings are not Unicode-normalized. This is a
specified local encoding, not a claim of RFC 8785 conformance.
"""
from __future__ import annotations

import base64
import binascii
from datetime import datetime
from fractions import Fraction
import hashlib
import hmac
import json
import re

VERSION = "0.1.0"
SCHEMA_VERSION = "1.0"
MAX_INPUT_BYTES = 16 * 1024 * 1024
MAX_DOCUMENT_BYTES = 4 * 1024 * 1024
MAX_POLICY_BYTES = 64 * 1024
MAX_DEPTH = 64
MAX_NODES = 300_000
MAX_SAFE_INTEGER = 9_007_199_254_740_991
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\Z", re.ASCII)
DECIMAL = re.compile(r"(?:0|[1-9][0-9]{0,17})(?:\.[0-9]{1,8})?\Z", re.ASCII)
SIGNED_DECIMAL = re.compile(r"-?(?:0|[1-9][0-9]{0,17})(?:\.[0-9]{1,8})?\Z", re.ASCII)
RATIONAL = re.compile(r"-?(?:0|[1-9][0-9]{0,2499})(?:/[1-9][0-9]{0,2499})?\Z", re.ASCII)
HEX = re.compile(r"[0-9a-f]{64}\Z", re.ASCII)
TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z\Z", re.ASCII)
DOCUMENT_NAMES = ("policy", "risk_request", "risk_response")
RECORD_KEYS = {"schema_version", "record_id", "actor_id", "issued_at", "policy_json", "risk_request_json", "risk_response_json"}
RECEIPT_KEYS = {"schema_version", "component_version", "receipt_type", "canonicalization", "payload", "sha256"}
PAYLOAD_KEYS = {"record_id", "actor_id", "issued_at", "risk_engine", "policy_decision", "assurance", "documents"}
DOCUMENT_KEYS = {"media_type", "encoding", "byte_length", "raw_sha256", "canonical_sha256", "content_base64"}


class EvidenceError(ValueError):
    """Input cannot be represented by the documented bounded receipt contract."""


def _fields(value, keys, label):
    if type(value) is not dict or set(value) != keys:
        raise EvidenceError(label + " must have exactly the documented fields.")


def _utf8(value, label, limit):
    if type(value) is str:
        if len(value) > limit:
            raise EvidenceError(label + " exceeds its byte limit.")
        try:
            raw = value.encode("utf-8", "strict")
        except UnicodeError as exc:
            raise EvidenceError(label + " contains an invalid Unicode scalar.") from exc
    elif type(value) is bytes:
        raw = value
    else:
        raise EvidenceError(label + " must be UTF-8 text or bytes.")
    if len(raw) > limit:
        raise EvidenceError(label + " exceeds its byte limit.")
    try:
        text = raw.decode("utf-8", "strict")
    except UnicodeError as exc:
        raise EvidenceError(label + " is not strict UTF-8.") from exc
    return raw, text


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise EvidenceError("Duplicate JSON key.")
        result[key] = value
    return result


def _integer_token(token):
    if token == "-0" or len(token) > 17:
        raise EvidenceError("JSON integers must be safe integers without negative zero.")
    value = int(token)
    if abs(value) > MAX_SAFE_INTEGER:
        raise EvidenceError("JSON integer exceeds the exact interoperable range.")
    return value


def _no_number(_token):
    raise EvidenceError("Fractional, exponent and nonfinite JSON numbers are unsupported; use exact strings.")


def _tree(value):
    pending = [(value, 0)]
    nodes = 0
    while pending:
        item, depth = pending.pop()
        nodes += 1
        if depth > MAX_DEPTH or nodes > MAX_NODES:
            raise EvidenceError("JSON exceeds its depth or node limit.")
        kind = type(item)
        if kind is dict:
            for key, child in item.items():
                if type(key) is not str:
                    raise EvidenceError("JSON object keys must be strings.")
                pending.extend(((key, depth + 1), (child, depth + 1)))
        elif kind is list:
            pending.extend((child, depth + 1) for child in item)
        elif kind is str:
            try:
                item.encode("utf-8", "strict")
            except UnicodeError as exc:
                raise EvidenceError("JSON contains a lone Unicode surrogate.") from exc
        elif kind is int:
            if abs(item) > MAX_SAFE_INTEGER:
                raise EvidenceError("JSON integer exceeds the exact interoperable range.")
        elif kind not in (bool, type(None)):
            raise EvidenceError("Unsupported JSON value; floating-point values are not accepted.")


def parse_json(raw, *, label="JSON", limit=MAX_INPUT_BYTES):
    _raw, text = _utf8(raw, label, limit)
    try:
        value = json.loads(text, object_pairs_hook=_pairs, parse_int=_integer_token,
                           parse_float=_no_number, parse_constant=_no_number)
        _tree(value)
        return value
    except (ValueError, RecursionError) as exc:
        if isinstance(exc, EvidenceError):
            raise
        raise EvidenceError(label + " is not supported strict JSON.") from exc


def canonical_json_bytes(value):
    """Return prl-json-v1 bytes, with no BOM, whitespace or final newline."""
    _tree(value)
    try:
        raw = json.dumps(value, ensure_ascii=False, allow_nan=False,
                         sort_keys=True, separators=(",", ":")).encode("utf-8")
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise EvidenceError("Cannot encode canonical JSON.") from exc
    if len(raw) > MAX_INPUT_BYTES:
        raise EvidenceError("Canonical JSON exceeds its byte limit.")
    return raw


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _hex(value, label):
    if type(value) is not str or HEX.fullmatch(value) is None:
        raise EvidenceError(label + " must be a lowercase SHA-256 hex digest.")
    return value


def _identifier(value, label):
    if type(value) is not str or IDENTIFIER.fullmatch(value) is None:
        raise EvidenceError(label + " must be a bounded ASCII identifier.")


def _text(value, label, limit):
    if type(value) is not str or not value.strip() or len(value) > limit:
        raise EvidenceError(label + " must be nonempty bounded text.")
    _utf8(value, label, limit * 4)


def _decimal(value, label, *, cap=False, positive=False):
    if type(value) is not str or DECIMAL.fullmatch(value) is None:
        raise EvidenceError(label + " must be a plain nonnegative decimal string.")
    result = Fraction(value)
    if (cap and result > 1) or (positive and result <= 0):
        raise EvidenceError(label + " is outside its supported range.")
    return result


def _rational(value, label):
    if type(value) is not str or RATIONAL.fullmatch(value) is None:
        raise EvidenceError(label + " must be a reduced rational string.")
    number = Fraction(value)
    if (str(number) != value or number.numerator.bit_length() > 8192
            or number.denominator.bit_length() > 8192):
        raise EvidenceError(label + " must be a bounded reduced rational string.")
    return number


def _validate_documents(policy, request, response):
    _fields(policy, {"policy_id", "policy_version", "scope", "thresholds"}, "policy")
    _identifier(policy["policy_id"], "policy_id")
    _text(policy["policy_version"], "policy_version", 32)
    _text(policy["scope"], "policy scope", 1000)
    thresholds = policy["thresholds"]
    if type(thresholds) is not dict or not 1 <= len(thresholds) <= 64 or "max_non_cash_weight" not in thresholds:
        raise EvidenceError("Policy needs bounded thresholds including max_non_cash_weight.")
    for key, value in thresholds.items():
        _identifier(key, "threshold name")
        if type(value) is not str or SIGNED_DECIMAL.fullmatch(value) is None:
            raise EvidenceError("Policy thresholds must be bounded decimal strings.")
    cap = _decimal(thresholds["max_non_cash_weight"], "policy cap", cap=True)
    _fields(request, {"schema_version", "accounts", "max_non_cash_weight"}, "risk request")
    if request["schema_version"] != "3.0":
        raise EvidenceError("Only the explicit risk schema 3.0 request is supported.")
    if _decimal(request["max_non_cash_weight"], "request cap", cap=True) != cap:
        raise EvidenceError("Policy and request caps disagree.")
    accounts = request["accounts"]
    if type(accounts) is not list or not 1 <= len(accounts) <= 1000:
        raise EvidenceError("Risk request must contain 1..1000 accounts.")
    lot_count = 0
    for account in accounts:
        _fields(account, {"account_id", "category", "lots"}, "risk account")
        if type(account["lots"]) is not list or not account["lots"]:
            raise EvidenceError("Each risk account needs lots.")
        lot_count += len(account["lots"])
        if lot_count > 10000:
            raise EvidenceError("Risk request exceeds 10000 lots.")
        for lot in account["lots"]:
            _fields(lot, {"lot_id", "ticker", "asset_class", "shares", "price", "cost_basis_per_share", "holding_period"}, "risk lot")
            _decimal(lot["shares"], "lot shares", positive=True)
            _decimal(lot["price"], "lot price", positive=True)
            _decimal(lot["cost_basis_per_share"], "lot basis")
    _fields(response, {"status", "result"}, "risk response")
    if response["status"] != "OK":
        raise EvidenceError("Risk response must be an OK assessment envelope.")
    result = response["result"]
    _fields(result, {"schema_version", "component_version", "arithmetic", "household", "remediation", "limitations"}, "risk result")
    if (result["schema_version"] != "3.0" or result["component_version"] != "0.3.0"
            or result["arithmetic"] != "exact_decimal_input_rational_output"):
        raise EvidenceError("Risk result must identify the exact supported v3 engine contract.")
    household, remediation = result["household"], result["remediation"]
    if type(household) is not dict or type(remediation) is not dict:
        raise EvidenceError("Risk result needs household and remediation objects.")
    for name, value in (("account_count", len(accounts)), ("lot_count", lot_count)):
        if type(household.get(name)) is not int or household[name] != value:
            raise EvidenceError("Risk request/response " + name + " disagreement.")
    for label, section in (("household", household), ("remediation", remediation)):
        if _rational(section.get("max_non_cash_weight"), label + " cap") != cap:
            raise EvidenceError("Policy/request/response caps disagree.")
    if type(result["limitations"]) is not list or not all(type(x) is str for x in result["limitations"]):
        raise EvidenceError("Risk limitations must be an array of strings.")


def generate_suitability_receipt(record):
    """Bind supplied data; do not rerun the risk engine or decide suitability."""
    _fields(record, RECORD_KEYS, "record")
    if record["schema_version"] != SCHEMA_VERSION:
        raise EvidenceError("Unsupported evidence schema_version; expected string 1.0.")
    _identifier(record["record_id"], "record_id")
    _identifier(record["actor_id"], "actor_id")
    stamp = record["issued_at"]
    if type(stamp) is not str or TIME.fullmatch(stamp) is None:
        raise EvidenceError("issued_at must be caller-supplied YYYY-MM-DDTHH:MM:SSZ.")
    try:
        datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError as exc:
        raise EvidenceError("issued_at is not a valid UTC calendar time.") from exc
    parsed, documents = {}, {}
    for name in DOCUMENT_NAMES:
        limit = MAX_POLICY_BYTES if name == "policy" else MAX_DOCUMENT_BYTES
        value = record[name + "_json"]
        if type(value) is not str:
            raise EvidenceError(name + "_json must retain the original UTF-8 text string.")
        raw, _ = _utf8(value, name, limit)
        parsed[name] = parse_json(raw, label=name, limit=limit)
        documents[name] = {"media_type": "application/json", "encoding": "base64", "byte_length": len(raw),
                           "raw_sha256": _sha(raw), "canonical_sha256": _sha(canonical_json_bytes(parsed[name])),
                           "content_base64": base64.b64encode(raw).decode("ascii")}
    _validate_documents(parsed["policy"], parsed["risk_request"], parsed["risk_response"])
    receipt = {"schema_version": SCHEMA_VERSION, "component_version": VERSION,
               "receipt_type": "prl-suitability-evidence", "canonicalization": "prl-json-v1",
               "payload": {"record_id": record["record_id"], "actor_id": record["actor_id"], "issued_at": stamp,
                           "risk_engine": {"name": "prl-risk-component", "schema_version": "3.0", "component_version": "0.3.0"},
                           "policy_decision": "NOT_EVALUATED", "assurance": "INTEGRITY_ONLY_UNAUTHENTICATED",
                           "documents": documents}}
    receipt["sha256"] = _sha(canonical_json_bytes(receipt))
    return receipt


def verify_suitability_receipt(receipt_json, *, expected_sha256=None, expected_raw_sha256=None, require_anchor=False):
    """Verify binding; caller controls the provenance of any expected digest.

    A canonical expected digest binds all original document bytes but permits
    different whitespace/key order in the outer receipt. A raw expected digest
    binds the exact serialized receipt bytes, including whitespace and newlines.
    """
    if type(require_anchor) is not bool:
        raise EvidenceError("require_anchor must be Boolean.")
    modes = []
    for value, name, mode in ((expected_sha256, "expected_sha256", "canonical_receipt"),
                              (expected_raw_sha256, "expected_raw_sha256", "raw_receipt")):
        if value is not None:
            _hex(value, name)
            modes.append(mode)
    # Invalid UTF-8 receipt bytes still have a meaningful raw digest. Report
    # them as failed verification; do not normalize or replacement-decode them.
    if type(receipt_json) is bytes:
        if len(receipt_json) > MAX_INPUT_BYTES:
            raise EvidenceError("receipt exceeds its byte limit.")
        raw = receipt_json
    else:
        raw, _ = _utf8(receipt_json, "receipt", MAX_INPUT_BYTES)
    raw_digest = _sha(raw)
    errors, computed = [], None
    try:
        receipt = parse_json(raw, label="receipt")
        _fields(receipt, RECEIPT_KEYS, "receipt")
        _hex(receipt["sha256"], "receipt sha256")
        unsigned = {key: value for key, value in receipt.items() if key != "sha256"}
        computed = _sha(canonical_json_bytes(unsigned))
        payload = receipt["payload"]
        _fields(payload, PAYLOAD_KEYS, "receipt payload")
        _fields(payload["documents"], set(DOCUMENT_NAMES), "receipt documents")
        record = {"schema_version": "1.0", **{name: payload[name] for name in ("record_id", "actor_id", "issued_at")}}
        for name in DOCUMENT_NAMES:
            document = payload["documents"][name]
            _fields(document, DOCUMENT_KEYS, name + " binding")
            limit = MAX_POLICY_BYTES if name == "policy" else MAX_DOCUMENT_BYTES
            encoded = document["content_base64"]
            if type(encoded) is not str or len(encoded) > 4 * ((limit + 2) // 3):
                raise EvidenceError(name + " base64 exceeds its bound or has the wrong type.")
            try:
                data = base64.b64decode(encoded, validate=True)
            except (ValueError, binascii.Error) as exc:
                raise EvidenceError(name + " is not strict base64.") from exc
            if base64.b64encode(data).decode("ascii") != encoded:
                raise EvidenceError(name + " base64 is not canonical.")
            _data, text = _utf8(data, name, limit)
            if type(document["byte_length"]) is not int or document["byte_length"] != len(data):
                raise EvidenceError(name + " byte_length disagrees with its actual bytes.")
            record[name + "_json"] = text
        rebuilt = generate_suitability_receipt(record)
        rebuilt_unsigned = {key: value for key, value in rebuilt.items() if key != "sha256"}
        if canonical_json_bytes(unsigned) != canonical_json_bytes(rebuilt_unsigned):
            raise EvidenceError("Receipt metadata or document hashes disagree with the reconstructed record.")
        if not hmac.compare_digest(receipt["sha256"], computed):
            errors.append("Receipt SHA-256 does not match its complete bound payload.")
    except EvidenceError as exc:
        errors.append(str(exc)[:250])
    if expected_sha256 is not None and (computed is None or not hmac.compare_digest(expected_sha256, computed)):
        errors.append("Canonical receipt digest differs from the caller-supplied expected digest.")
    if expected_raw_sha256 is not None and not hmac.compare_digest(expected_raw_sha256, raw_digest):
        errors.append("Raw receipt bytes differ from the caller-supplied expected digest.")
    if require_anchor and not modes:
        errors.append("An independently retained expected digest is required by this verification mode.")
    valid = not errors
    return {"schema_version": SCHEMA_VERSION, "component_version": VERSION, "valid": valid,
            "status": "VERIFICATION_FAILED" if not valid else "MATCHES_CALLER_ANCHOR" if modes else "SELF_CONSISTENT_UNANCHORED",
            "computed_receipt_sha256": computed, "raw_receipt_sha256": raw_digest, "anchor_modes": modes, "errors": errors}
