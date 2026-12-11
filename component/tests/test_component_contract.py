import copy
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from prl_risk_component import ContractError, analyze
from prl_risk_component.contract import MAX_POSITIONS


def request():
    return {
        "schema_version": "1.0",
        "holdings": [
            {"ticker": "AAA", "shares": 10, "price": 100, "sector": "Technology"},
            {"ticker": "BBB", "shares": 20, "price": 50, "sector": "Utilities"},
        ],
        "scenario": {"name": "Broad market selloff", "shock": -0.1},
    }


class ContractTests(unittest.TestCase):
    def test_exact_example_and_no_input_mutation(self):
        value = request()
        original = copy.deepcopy(value)
        result = analyze(value)
        self.assertEqual(result["total_market_value"], 2000)
        self.assertEqual(result["concentration_hhi"], 0.5)
        self.assertEqual(result["scenario"]["total_pnl"], -200)
        self.assertEqual(result["scenario"]["stressed_total"], 1800)
        self.assertEqual(result["component_version"], "0.1.1")
        self.assertEqual(value, original)

    def test_technology_heuristic_is_explicit(self):
        value = request()
        value["scenario"] = {"name": "Technology drawdown", "shock": -0.2}
        result = analyze(value)
        self.assertAlmostEqual(result["scenario"]["total_pnl"], -270)
        self.assertAlmostEqual(result["positions"][1]["applied_shock"], -0.07)

    def test_full_wipe_is_valid(self):
        value = request()
        value["scenario"]["shock"] = -1
        self.assertEqual(analyze(value)["scenario"]["stressed_total"], 0)

    def test_portfolio_retains_small_surviving_position(self):
        data = request()
        data["holdings"][0].update(shares=1, price=1e16)
        data["holdings"][1].update(shares=1, price=1)
        data["scenario"] = {"name": "Technology drawdown", "shock": -1}
        for holdings in (data["holdings"], list(reversed(data["holdings"]))):
            with self.subTest(first=holdings[0]["ticker"]):
                result = analyze(dict(data, holdings=holdings))
                remaining = [row["stressed_value"] for row in result["positions"]]
                self.assertEqual(sorted(remaining), [0, 0.65])
                self.assertEqual(result["scenario"]["stressed_total"], 0.65)

    def test_position_retains_value_at_near_total_loss(self):
        data = request()
        data["holdings"] = [{"ticker": "AAA", "price": 3, "shares": 1}]
        data["scenario"]["shock"] = math.nextafter(-1.0, 0.0)
        # The exact surviving fraction of this binary64 shock is 2**-53.
        expected = 3 * 2.0**-53
        result = analyze(data)
        self.assertEqual(result["positions"][0]["stressed_value"], expected)
        self.assertEqual(result["scenario"]["stressed_total"], expected)

    def test_duplicate_ticker_normalization_rejected(self):
        value = request()
        value["holdings"][1]["ticker"] = " aaa "
        with self.assertRaisesRegex(ContractError, "Duplicate"):
            analyze(value)

    def test_invalid_numeric_values_not_coerced(self):
        for value in [True, False, "10", None, float("nan"), float("inf"), 0, -1, 10**500]:
            with self.subTest(value=repr(value)[:30]):
                data = request()
                data["holdings"][0]["shares"] = value
                with self.assertRaises(ContractError):
                    analyze(data)

    def test_nonfinite_shock_and_range_rejected(self):
        for shock in [True, "0.1", float("nan"), float("inf"), -1.001, 1.001]:
            with self.subTest(shock=str(shock)):
                value = request()
                value["scenario"]["shock"] = shock
                with self.assertRaises(ContractError):
                    analyze(value)

    def test_contract_version_required(self):
        for version in [1, None, "2.0"]:
            value = request()
            value["schema_version"] = version
            with self.assertRaises(ContractError):
                analyze(value)

    def test_unknown_fields_rejected_at_every_level(self):
        for level in ["root", "holding", "scenario"]:
            value = request()
            target = value if level == "root" else value["holdings"][0] if level == "holding" else value["scenario"]
            target["unsupported"] = 1
            with self.assertRaises(ContractError):
                analyze(value)

    def test_required_fields_and_shapes(self):
        for data in [None, [], {}, {"schema_version": "1.0"}, {**request(), "holdings": {}},
                     {**request(), "scenario": []}]:
            with self.subTest(data=str(data)[:50]):
                with self.assertRaises(ContractError):
                    analyze(data)

    def test_row_limit_and_empty_input(self):
        for holdings in [[], [{}] * (MAX_POSITIONS + 1)]:
            value = request()
            value["holdings"] = holdings
            with self.assertRaises(ContractError):
                analyze(value)

    def test_ticker_and_sector_validation(self):
        for field, invalids in [("ticker", ["", "<script>", "A"*33, None]), ("sector", ["", "X"*101, 7])]:
            for invalid in invalids:
                value = request()
                value["holdings"][0][field] = invalid
                with self.assertRaises(ContractError):
                    analyze(value)

    def test_market_value_overflow_and_underflow(self):
        for number in [1e308, 1e-300]:
            value = request()
            value["holdings"][0]["shares"] = number
            value["holdings"][0]["price"] = number
            with self.assertRaises(ContractError):
                analyze(value)

    def test_stressed_output_overflow(self):
        value = request()
        value["holdings"] = [{"ticker": "ONE", "shares": 1, "price": 1e308}]
        value["scenario"]["shock"] = 1
        with self.assertRaisesRegex(ContractError, "finite"):
            analyze(value)

    def test_unknown_scenario_rejected(self):
        value = request()
        value["scenario"]["name"] = "Guaranteed profit"
        with self.assertRaises(ContractError):
            analyze(value)

    def test_single_position_and_unclassified_default(self):
        value = request()
        value["holdings"] = [{"ticker": "one", "shares": 2, "price": 3}]
        result = analyze(value)
        self.assertEqual(result["concentration_hhi"], 1)
        self.assertEqual(result["positions"][0]["ticker"], "ONE")
        self.assertEqual(result["positions"][0]["sector"], "Unclassified")

    def test_vendored_core_is_exact_inspected_source(self):
        digest = hashlib.sha256((ROOT/"prl_risk_component/_core.py").read_bytes()).hexdigest()
        self.assertEqual(digest, "fd49863e6ff939834351457f00c615178a703b11c5c8ffc9f789426f69cb0f02")


class CliTests(unittest.TestCase):
    def call_cli(self, content):
        return subprocess.run([sys.executable, "-m", "prl_risk_component"],
                              input=content, cwd=ROOT, capture_output=True, timeout=10)

    def test_valid_cli_is_json_and_success(self):
        proc = self.call_cli(json.dumps(request()).encode())
        self.assertEqual(proc.returncode, 0, proc.stderr.decode())
        self.assertEqual(json.loads(proc.stdout)["result"]["total_market_value"], 2000)
        self.assertEqual(proc.stderr, b"")

    def test_bad_json_duplicate_key_and_nonfinite_are_structured_errors(self):
        for content in [b"{", b'{"x":1,"x":2}', b'{"x":NaN}', b"\xff"]:
            proc = self.call_cli(content)
            self.assertEqual(proc.returncode, 2)
            self.assertEqual(json.loads(proc.stdout)["status"], "INVALID_INPUT")
            self.assertEqual(proc.stderr, b"")

    def test_oversized_payload_rejected(self):
        proc = self.call_cli(b" " * 1_048_577)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("exceeds", json.loads(proc.stdout)["error"])

    def test_extreme_integer_rejected_without_traceback(self):
        proc = self.call_cli(b"9" * 5000)
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(json.loads(proc.stdout)["status"], "INVALID_INPUT")
        self.assertEqual(proc.stderr, b"")


if __name__ == "__main__":
    unittest.main()
