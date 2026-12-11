"""Independent byte/hash oracles, anchored tamper cases and strict boundaries."""
from __future__ import annotations

import base64
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from prl_fiduciary_evidence import (EvidenceError, __version__, canonical_json_bytes,
    generate_suitability_receipt, verify_suitability_receipt)
from prl_fiduciary_evidence import receipt as contract


def sample():
    return json.loads((ROOT / "examples/generate_record.json").read_text())


def independent_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def independent_sha(raw):
    return hashlib.sha256(raw).hexdigest()


def resign(receipt):
    receipt["sha256"] = independent_sha(independent_json({k: v for k, v in receipt.items() if k != "sha256"}))
    return independent_json(receipt)


class CanonicalJsonTests(unittest.TestCase):
    def test_exact_utf8_codepoint_order_and_escape_oracle(self):
        value = {"\U0001f600": "line\nquote\"\\", "\ue000": "é", "a": [True, None, -3]}
        expected = '{"a":[true,null,-3],"\ue000":"é","😀":"line\\nquote\\\"\\\\"}'.encode()
        self.assertEqual(canonical_json_bytes(value), expected)
        self.assertEqual(contract.parse_json(expected), value)

    def test_sha256_known_vector_and_no_trailing_newline(self):
        self.assertEqual(independent_sha(b"abc"), "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
        self.assertEqual(canonical_json_bytes({"b": 2, "a": 1}), b'{"a":1,"b":2}')

    def test_duplicate_decoded_keys_and_nested_duplicates_rejected(self):
        for raw in (b'{"a":1,"a":2}', b'{"a":1,"\\u0061":2}', b'{"outer":{"x":1,"x":2}}'):
            with self.subTest(raw=raw), self.assertRaises(EvidenceError):
                contract.parse_json(raw)

    def test_numeric_tokens_are_not_silently_coerced(self):
        for token in ("-0", "1.0", "1e0", "1E+0", "NaN", "Infinity", "-Infinity", "9007199254740992", "-9007199254740992", "9" * 5000):
            with self.subTest(token=token[:24]), self.assertRaises(EvidenceError):
                contract.parse_json('{"number":' + token + '}')
        for value in (-9007199254740991, 0, 9007199254740991):
            self.assertEqual(contract.parse_json(str(value)), value)

    def test_programmatic_non_json_values_and_cycles_fail_boundedly(self):
        cycle = []; cycle.append(cycle)
        for value in (1.0, float("nan"), float("inf"), {1: "not a string key"}, {"set": {1}}, cycle):
            with self.subTest(kind=type(value).__name__), self.assertRaises(EvidenceError):
                canonical_json_bytes(value)

    def test_invalid_unicode_utf8_bom_and_trailing_documents_rejected(self):
        for raw in (b'"\\ud800"', b'{"\\udfff":0}', b'"\xff"', b'\xef\xbb\xbf{}', b'{}{}', b'{} trailing'):
            with self.subTest(raw=raw), self.assertRaises(EvidenceError):
                contract.parse_json(raw)
        self.assertEqual(contract.parse_json(b'"\\ud83d\\ude00"'), "😀")

    def test_unicode_composition_and_lookalike_keys_are_not_normalized(self):
        value = {"é": 1, "e\u0301": 2, "a": 3, "а": 4}
        self.assertEqual(len(contract.parse_json(canonical_json_bytes(value))), 4)
        self.assertNotEqual(canonical_json_bytes("é"), canonical_json_bytes("e\u0301"))

    def test_depth_and_node_limits_have_actual_boundary_checks(self):
        value = 0
        for _ in range(contract.MAX_DEPTH): value = [value]
        canonical_json_bytes(value)
        with self.assertRaises(EvidenceError): canonical_json_bytes([value])
        canonical_json_bytes([None] * (contract.MAX_NODES - 1))
        with self.assertRaises(EvidenceError): canonical_json_bytes([None] * contract.MAX_NODES)


class GenerationTests(unittest.TestCase):
    def test_full_v3_sample_binding_and_independent_hash_oracles(self):
        record = sample(); before = deepcopy(record)
        result = generate_suitability_receipt(record)
        self.assertEqual(record, before)
        self.assertEqual(result["sha256"], independent_sha(independent_json({k:v for k,v in result.items() if k != "sha256"})))
        for name in contract.DOCUMENT_NAMES:
            raw = record[name + "_json"].encode()
            bound = result["payload"]["documents"][name]
            self.assertEqual(base64.b64decode(bound["content_base64"]), raw)
            self.assertEqual(bound["byte_length"], len(raw))
            self.assertEqual(bound["raw_sha256"], independent_sha(raw))
            self.assertEqual(bound["canonical_sha256"], independent_sha(independent_json(json.loads(raw))))
        self.assertEqual(result["payload"]["policy_decision"], "NOT_EVALUATED")
        self.assertEqual(result["payload"]["assurance"], "INTEGRITY_ONLY_UNAUTHENTICATED")
        self.assertEqual(__version__, "0.1.0")

    def test_deterministic_record_and_committed_example(self):
        first = canonical_json_bytes(generate_suitability_receipt(sample()))
        self.assertEqual(first, canonical_json_bytes(generate_suitability_receipt(sample())))
        self.assertEqual(first, (ROOT / "examples/receipt.json").read_bytes())

    def test_source_whitespace_changes_raw_binding_but_not_semantic_hash(self):
        first = generate_suitability_receipt(sample())
        changed = sample(); changed["risk_request_json"] += "\r\n "
        second = generate_suitability_receipt(changed)
        a, b = [r["payload"]["documents"]["risk_request"] for r in (first, second)]
        self.assertEqual(a["canonical_sha256"], b["canonical_sha256"])
        self.assertNotEqual(a["raw_sha256"], b["raw_sha256"])
        self.assertNotEqual(first["sha256"], second["sha256"])

    def test_schema_exact_fields_and_document_text_types(self):
        for change in ("extra", "missing", "version", "document_type"):
            record = sample()
            if change == "extra": record["extra"] = True
            elif change == "missing": del record["actor_id"]
            elif change == "version": record["schema_version"] = 1
            else: record["policy_json"] = json.loads(record["policy_json"])
            with self.subTest(change=change), self.assertRaises(EvidenceError): generate_suitability_receipt(record)

    def test_identifiers_are_bounded_and_do_not_normalize(self):
        for value in ("", " leading", "space inside", "é", "x" * 129, 1, True):
            with self.subTest(value=value):
                record = sample(); record["record_id"] = value
                with self.assertRaises(EvidenceError): generate_suitability_receipt(record)
        record = sample(); record["record_id"] = "x" * 128
        self.assertEqual(generate_suitability_receipt(record)["payload"]["record_id"], "x" * 128)

    def test_timestamp_requires_real_calendar_utc_seconds_and_is_bound(self):
        for value in ("2025-02-29T00:00:00Z", "2026-13-01T00:00:00Z", "2026-01-01T24:00:00Z", "2026-01-01T00:00:60Z", "2026-01-01T00:00:00+00:00", "2026-01-01T00:00:00.000Z", "0000-01-01T00:00:00Z", None):
            record = sample(); record["issued_at"] = value
            with self.subTest(value=value), self.assertRaises(EvidenceError): generate_suitability_receipt(record)
        record = sample(); record["issued_at"] = "2024-02-29T23:59:59Z"
        self.assertNotEqual(generate_suitability_receipt(record)["sha256"], generate_suitability_receipt(sample())["sha256"])

    def test_policy_threshold_types_keys_scope_and_limits(self):
        for change in ("missing_cap", "float", "exponent_string", "negative_cap", "large_cap", "extra", "empty_scope", "too_many"):
            record = sample(); policy = json.loads(record["policy_json"])
            if change == "missing_cap": policy["thresholds"] = {}
            elif change == "extra": policy["unknown"] = "metadata"
            elif change == "empty_scope": policy["scope"] = "   "
            elif change == "too_many": policy["thresholds"].update({"T"+str(i):"1" for i in range(64)})
            else: policy["thresholds"]["max_non_cash_weight"] = {"float":0.25,"exponent_string":"2.5e-1","negative_cap":"-0.25","large_cap":"1.1"}[change]
            record["policy_json"] = json.dumps(policy)
            with self.subTest(change=change), self.assertRaises(EvidenceError): generate_suitability_receipt(record)

    def test_policy_request_and_both_response_caps_must_agree(self):
        for field in ("policy", "request", "household", "remediation"):
            record = sample()
            if field == "policy":
                obj = json.loads(record["policy_json"]); obj["thresholds"]["max_non_cash_weight"] = "0.5"; record["policy_json"] = json.dumps(obj)
            elif field == "request":
                obj = json.loads(record["risk_request_json"]); obj["max_non_cash_weight"] = "0.5"; record["risk_request_json"] = json.dumps(obj)
            else:
                obj = json.loads(record["risk_response_json"]); obj["result"][field]["max_non_cash_weight"] = "1/2"; record["risk_response_json"] = json.dumps(obj)
            with self.subTest(field=field), self.assertRaises(EvidenceError): generate_suitability_receipt(record)

    def test_risk_contract_counts_and_reduced_rational_reject_ambiguity(self):
        for change in ("version", "engine", "account_count", "lot_count", "bool_count", "unreduced", "zero_denominator"):
            record = sample(); response = json.loads(record["risk_response_json"])
            result = response["result"]
            if change == "version": result["schema_version"] = "2.0"
            elif change == "engine": result["component_version"] = "0.3.1"
            elif change == "bool_count": result["household"]["account_count"] = True
            elif change in ("account_count", "lot_count"): result["household"][change] += 1
            else: result["household"]["max_non_cash_weight"] = "2/8" if change == "unreduced" else "1/0"
            record["risk_response_json"] = json.dumps(response)
            with self.subTest(change=change), self.assertRaises(EvidenceError): generate_suitability_receipt(record)

    def test_request_lot_decimal_types_and_positive_values(self):
        for field, value in (("shares","0"),("price","0"),("cost_basis_per_share","-1"),("shares",1),("price",True),("shares","01"),("price","0.000000001")):
            record = sample(); request = json.loads(record["risk_request_json"])
            request["accounts"][0]["lots"][0][field] = value
            record["risk_request_json"] = json.dumps(request)
            with self.subTest(field=field,value=value), self.assertRaises(EvidenceError): generate_suitability_receipt(record)

    def test_original_policy_and_request_exact_byte_bounds(self):
        for name, limit in (("policy_json",contract.MAX_POLICY_BYTES),("risk_request_json",contract.MAX_DOCUMENT_BYTES)):
            record = sample(); value = record[name]
            record[name] = " " * (limit - len(value.encode())) + value
            receipt = generate_suitability_receipt(record)
            self.assertEqual(receipt["payload"]["documents"][name[:-5]]["byte_length"], limit)
            record[name] += " "
            with self.subTest(name=name), self.assertRaises(EvidenceError): generate_suitability_receipt(record)

    def test_stress_metadata_is_bound_without_claiming_recomputation(self):
        record = sample(); response = json.loads(record["risk_response_json"])
        response["result"]["household"]["caller_stress_assumption"] = {"market":"-0.25","scope":"illustrative"}
        record["risk_response_json"] = json.dumps(response)
        original = generate_suitability_receipt(record)
        response["result"]["household"]["caller_stress_assumption"]["market"] = "-0.50"
        record["risk_response_json"] = json.dumps(response)
        self.assertNotEqual(original["sha256"], generate_suitability_receipt(record)["sha256"])
        self.assertEqual(original["payload"]["policy_decision"], "NOT_EVALUATED")


class VerificationTests(unittest.TestCase):
    def setUp(self):
        self.receipt = generate_suitability_receipt(sample())
        self.raw = canonical_json_bytes(self.receipt)

    def test_unanchored_is_explicit_not_authenticated(self):
        result = verify_suitability_receipt(self.raw)
        self.assertTrue(result["valid"])
        self.assertEqual(result["status"], "SELF_CONSISTENT_UNANCHORED")
        self.assertEqual(result["anchor_modes"], [])
        self.assertFalse(verify_suitability_receipt(self.raw,require_anchor=True)["valid"])

    def test_both_independent_anchor_modes_match(self):
        result = verify_suitability_receipt(self.raw,expected_sha256=self.receipt["sha256"],expected_raw_sha256=independent_sha(self.raw),require_anchor=True)
        self.assertTrue(result["valid"])
        self.assertEqual(result["status"], "MATCHES_CALLER_ANCHOR")
        self.assertEqual(result["anchor_modes"], ["canonical_receipt","raw_receipt"])

    def test_outer_whitespace_differs_under_raw_but_not_canonical_anchor(self):
        changed = self.raw + b"\n"
        self.assertTrue(verify_suitability_receipt(changed,expected_sha256=self.receipt["sha256"])["valid"])
        self.assertFalse(verify_suitability_receipt(changed,expected_raw_sha256=independent_sha(self.raw))["valid"])

    def test_altered_data_rehashed_by_attacker_still_fails_original_anchor(self):
        record = sample(); record["issued_at"] = "2026-12-10T20:00:01Z"
        forged = canonical_json_bytes(generate_suitability_receipt(record))
        self.assertTrue(verify_suitability_receipt(forged)["valid"])
        self.assertFalse(verify_suitability_receipt(forged,expected_sha256=self.receipt["sha256"],require_anchor=True)["valid"])
        self.assertFalse(verify_suitability_receipt(forged,expected_raw_sha256=independent_sha(self.raw),require_anchor=True)["valid"])

    def test_rehashing_outer_receipt_cannot_hide_incorrect_document_bindings(self):
        for field,value in (("raw_sha256","0"*64),("canonical_sha256","0"*64),("byte_length",True),("media_type","text/plain"),("encoding","base64url")):
            forged = deepcopy(self.receipt)
            forged["payload"]["documents"]["policy"][field] = value
            with self.subTest(field=field): self.assertFalse(verify_suitability_receipt(resign(forged))["valid"])

    def test_base64_content_and_noncanonical_encoding_tampering_rejected(self):
        for encoded in ("@@@", "Zg===", "Zh==", "Zm9v\n", "é", 42):
            forged = deepcopy(self.receipt); forged["payload"]["documents"]["policy"]["content_base64"] = encoded
            with self.subTest(encoded=encoded): self.assertFalse(verify_suitability_receipt(resign(forged))["valid"])

    def test_claimed_assurance_identity_or_algorithm_cannot_be_rewritten(self):
        for change in ("assurance", "policy_decision", "engine", "version", "algorithm", "extra"):
            forged = deepcopy(self.receipt)
            if change == "engine": forged["payload"]["risk_engine"]["component_version"] = "9.9.9"
            elif change == "version": forged["schema_version"] = "2.0"
            elif change == "algorithm": forged["canonicalization"] = "other"
            elif change == "extra": forged["unknown"] = "data"
            else: forged["payload"][change] = "CERTIFIED"
            with self.subTest(change=change): self.assertFalse(verify_suitability_receipt(resign(forged))["valid"])

    def test_malformed_receipt_and_invalid_utf8_are_failed_verdicts(self):
        for raw in (b"null",b"[]",b"{}",b"not json",b"\xff",b'{"x":1,"x":2}',b'{"x":NaN}',b'"\\ud800"'):
            with self.subTest(raw=raw):
                result = verify_suitability_receipt(raw)
                self.assertFalse(result["valid"])
                self.assertEqual(result["raw_receipt_sha256"], independent_sha(raw))
                self.assertTrue(result["errors"])

    def test_bad_anchor_options_and_oversized_receipt_reject_cleanly(self):
        for options in ({"expected_sha256":"ABC"},{"expected_raw_sha256":"A"*64},{"expected_sha256":True},{"require_anchor":1}):
            with self.subTest(options=options), self.assertRaises(EvidenceError): verify_suitability_receipt(self.raw,**options)
        with self.assertRaises(EvidenceError): verify_suitability_receipt(b" " * (contract.MAX_INPUT_BYTES+1))
        with self.assertRaises(EvidenceError): verify_suitability_receipt(self.receipt)

    def test_exact_receipt_byte_limit_remains_verifiable(self):
        bounded = b" " * (contract.MAX_INPUT_BYTES-len(self.raw)) + self.raw
        self.assertTrue(verify_suitability_receipt(bounded,expected_raw_sha256=independent_sha(bounded))["valid"])

    def test_every_document_byte_position_is_bound_to_independent_raw_digest(self):
        # Exhaustively perturb one byte at every position of each original
        # document. The raw digest is independently computed, not a rehash of
        # the implementation's own claimed digest or parsed object.
        for name in contract.DOCUMENT_NAMES:
            bound = self.receipt["payload"]["documents"][name]
            original = base64.b64decode(bound["content_base64"])
            for index in range(len(original)):
                changed = original[:index] + bytes([original[index] ^ 1]) + original[index+1:]
                self.assertNotEqual(independent_sha(changed), bound["raw_sha256"], (name,index))

    def test_single_byte_mutations_across_receipt_segments_fail_strong_verification(self):
        anchor = independent_sha(self.raw)
        positions = {0,len(self.raw)-1,*range(0,len(self.raw),97)}
        for index in positions:
            changed = self.raw[:index] + bytes([self.raw[index]^1]) + self.raw[index+1:]
            with self.subTest(index=index): self.assertFalse(verify_suitability_receipt(changed,expected_raw_sha256=anchor,require_anchor=True)["valid"])


class CliTests(unittest.TestCase):
    def cli(self, operation, raw, *arguments):
        return subprocess.run([sys.executable,"-m","prl_fiduciary_evidence",operation,*arguments],input=raw,capture_output=True,cwd=ROOT,timeout=20)

    def test_generate_emits_exact_canonical_receipt_bytes(self):
        result = self.cli("generate",(ROOT/"examples/generate_record.json").read_bytes())
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(result.stderr,b"")
        self.assertEqual(result.stdout,(ROOT/"examples/receipt.json").read_bytes())
        self.assertFalse(result.stdout.endswith(b"\n"))

    def test_strong_verify_exit_codes_and_empty_stderr(self):
        raw = (ROOT/"examples/receipt.json").read_bytes()
        for digest,code in ((independent_sha(raw),0),("0"*64,1)):
            with self.subTest(code=code):
                result = self.cli("verify",raw,"--expected-raw-sha256",digest,"--require-anchor")
                self.assertEqual(result.returncode,code)
                self.assertEqual(result.stderr,b"")
                self.assertEqual(json.loads(result.stdout)["valid"],code==0)

    def test_require_anchor_and_malformed_receipt_fail_without_traceback(self):
        for raw,args in (((ROOT/"examples/receipt.json").read_bytes(),("--require-anchor",)),(b"\xff",()),(b"{bad",())):
            result = self.cli("verify",raw,*args)
            self.assertEqual(result.returncode,1)
            self.assertEqual(result.stderr,b"")
            self.assertEqual(json.loads(result.stdout)["status"],"VERIFICATION_FAILED")

    def test_bad_record_duplicate_numeric_and_deep_json_are_structured(self):
        for raw in (b'{"x":1,"x":2}',b'{"x":1.0}',b'{"x":'+b'9'*5000+b'}',b'['*1100+b'0'+b']'*1100,b'{}'):
            with self.subTest(size=len(raw)):
                result = self.cli("generate",raw)
                self.assertEqual(result.returncode,2)
                self.assertEqual(result.stderr,b"")
                self.assertEqual(json.loads(result.stdout)["status"],"INVALID_INPUT")

    def test_input_byte_limit_is_enforced_before_parsing(self):
        result = self.cli("generate",b" "*(contract.MAX_INPUT_BYTES+1))
        self.assertEqual(result.returncode,2)
        self.assertEqual(result.stderr,b"")
        self.assertIn("16777216",json.loads(result.stdout)["error"])

    def test_unknown_cli_arguments_and_bad_expected_digest_are_structured(self):
        for operation,args in (("unknown",()),("verify",("--bad",)),("verify",("--expected-sha256","wrong"))):
            result = self.cli(operation,b"{}",*args)
            self.assertEqual(result.returncode,2)
            self.assertEqual(result.stderr,b"")
            self.assertEqual(json.loads(result.stdout)["status"],"INVALID_INPUT")


if __name__ == "__main__":
    unittest.main()
