"""Independent numerical oracles and opt-in/boundary/preservation checks."""
import copy
from fractions import Fraction
import hashlib
import itertools
import json
import math
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from prl_risk_component import ContractError, __version__, analyze, analyze_v2
from prl_risk_component.stress import ASSET_CLASSES, list_presets


def request():
    return {
        "schema_version": "2.0",
        "holdings": [
            {"ticker": "A", "shares": 6, "price": 1, "asset_class": "equity"},
            {"ticker": "B", "shares": 3, "price": 1, "asset_class": "bond"},
            {"ticker": "USD", "shares": 1, "price": 1, "asset_class": "cash"},
        ],
        "stress": {"mode": "custom", "name": "Exact binary fractions", "shocks": [
            {"ticker": "A", "shock": -0.5}, {"ticker": "B", "shock": 0.25},
            {"ticker": "USD", "shock": 0},
        ]},
        "limits": {"max_hhi": 0.45, "max_top1_weight": 0.6, "max_top5_weight": 1},
        "rebalance": {"max_non_cash_weight": 0.25},
    }


def preset_request(holdings):
    return {"schema_version": "2.0", "holdings": holdings,
            "stress": {"mode": "preset", "name": "ILLUSTRATIVE_EQUITY_CREDIT"}}


def row(ticker="A", value=1, kind="equity"):
    return {"ticker": ticker, "shares": 1, "price": value, "asset_class": kind}


class V2NumericalTests(unittest.TestCase):
    def test_independent_fraction_oracle_and_input_unchanged(self):
        data = request()
        original = copy.deepcopy(data)
        result = analyze_v2(data)
        # Integers and binary fraction shocks make every notional oracle exact.
        amounts = [Fraction(6), Fraction(3), Fraction(1)]
        shocks = [Fraction(-1, 2), Fraction(1, 4), Fraction(0)]
        total = sum(amounts)
        expected_pnl = sum(a*s for a, s in zip(amounts, shocks))
        expected_surviving = sum(a*(1+s) for a, s in zip(amounts, shocks))
        expected_hhi = sum((a/total)**2 for a in amounts)
        self.assertEqual(result["total_market_value"], float(total))
        self.assertEqual(result["stress"]["total_pnl"], float(expected_pnl))
        self.assertEqual(result["stress"]["stressed_total"], float(expected_surviving))
        self.assertEqual(result["stress"]["portfolio_return"], float(expected_pnl/total))
        self.assertAlmostEqual(result["concentration"]["hhi"], float(expected_hhi), places=15)
        self.assertAlmostEqual(result["concentration"]["effective_positions"], float(1/expected_hhi), places=14)
        self.assertEqual(data, original)

    def test_top_one_top_five_independent_exact_oracle(self):
        result = analyze_v2(preset_request([row(f"P{i}") for i in range(8)]))
        metrics = result["concentration"]
        self.assertEqual(metrics["hhi"], 1/8)
        self.assertEqual(metrics["effective_positions"], 8)
        self.assertEqual(metrics["top1_weight"], 1/8)
        self.assertEqual(metrics["top5_weight"], 5/8)

    def test_alerts_distinguish_breach_from_equal_limit(self):
        result = analyze_v2(request())["concentration"]
        self.assertEqual([x["breached"] for x in result["alerts"]], [True, False, False])
        self.assertFalse(result["within_supplied_limits"])

    def test_absent_limits_do_not_claim_compliance(self):
        result = analyze_v2(preset_request([row()]))["concentration"]
        self.assertIsNone(result["within_supplied_limits"])
        self.assertIsNone(result["limits"])
        self.assertEqual(result["alerts"], [])
        self.assertEqual(result["effective_positions"], 1)

    def test_four_illustrative_presets_against_literal_vectors(self):
        expected = {
            "ILLUSTRATIVE_EQUITY_CREDIT": [-0.45, -0.45, -0.15, -0.01, -0.02, -0.30],
            "ILLUSTRATIVE_LIQUIDITY": [-0.34, -0.40, -0.12, -0.005, -0.01, -0.25],
            "ILLUSTRATIVE_RATE_DURATION": [-0.25, -0.33, -0.20, -0.005, -0.02, -0.15],
            "ILLUSTRATIVE_TECH_CONCENTRATION": [-0.15, -0.45, -0.05, -0.005, -0.01, -0.10],
        }
        self.assertEqual(set(list_presets()), set(expected))
        for name, shocks in expected.items():
            with self.subTest(preset=name):
                data = preset_request([row(f"P{i}", 100, kind) for i, kind in enumerate(ASSET_CLASSES)])
                data["stress"]["name"] = name
                result = analyze_v2(data)
                self.assertEqual([p["applied_shock"] for p in result["positions"]], shocks)
                expected_pnl = sum(Fraction(str(s))*100 for s in shocks)
                self.assertAlmostEqual(result["stress"]["total_pnl"], float(expected_pnl), places=12)
                self.assertEqual(result["stress"]["calibration"], "illustrative_not_historical")
                self.assertNotEqual(result["stress"]["asset_class_shocks"]["cash"], 0)
                self.assertNotEqual(result["stress"]["asset_class_shocks"]["tbill"], 0)

    def test_preset_copy_cannot_change_future_analyses(self):
        copy_of_presets = list_presets()
        copy_of_presets["ILLUSTRATIVE_EQUITY_CREDIT"]["equity"] = 1
        self.assertEqual(analyze_v2(preset_request([row()]))["positions"][0]["applied_shock"], -0.45)

    def test_ticker_and_sector_do_not_infer_asset_class(self):
        data = preset_request([dict(row("CASH", 100, "equity"), sector="Cash equivalents"),
                               dict(row("BIL", 100, "bond"), sector="Technology")])
        results = {p["ticker"]: p["applied_shock"] for p in analyze_v2(data)["positions"]}
        self.assertEqual(results, {"BIL": -0.15, "CASH": -0.45})

    def test_canonical_output_independent_of_input_order(self):
        data = request()
        expected = analyze_v2(data)
        data["holdings"].reverse()
        data["stress"]["shocks"].reverse()
        self.assertEqual(analyze_v2(data), expected)

    def test_normalized_custom_tickers_are_matched(self):
        data = request()
        data["holdings"][0]["ticker"] = " a "
        data["stress"]["shocks"][0]["ticker"] = " a "
        self.assertEqual(analyze_v2(data)["positions"][0]["ticker"], "A")

    def test_near_total_loss_preserves_fractional_residual(self):
        data = preset_request([row(value=3)])
        data["stress"] = {"mode": "custom", "name": "Near wipe", "shocks": [
            {"ticker": "A", "shock": math.nextafter(-1.0, 0.0)}]}
        result = analyze_v2(data)
        self.assertEqual(result["positions"][0]["stressed_value"], 3*2.0**-53)
        self.assertEqual(result["stress"]["stressed_total"], 3*2.0**-53)

    def test_small_survivor_not_lost_to_aggregate_cancellation(self):
        data = preset_request([row("A", 1e16), row("B", 1)])
        data["stress"] = {"mode": "custom", "name": "Mixed wipe", "shocks": [
            {"ticker": "A", "shock": -1}, {"ticker": "B", "shock": -0.35}]}
        self.assertEqual(analyze_v2(data)["stress"]["stressed_total"], 0.65)

    def test_minimum_subnormal_positive_positions(self):
        data = preset_request([row("A", 5e-324), row("B", 5e-324)])
        result = analyze_v2(data)
        self.assertEqual(result["total_market_value"], 1e-323)
        self.assertEqual(result["concentration"]["hhi"], 0.5)
        json.dumps(result, allow_nan=False)

    def test_exact_ten_thousand_positions_are_accepted_and_finite(self):
        result = analyze_v2(preset_request([row(f"P{i:05}") for i in range(10_000)]))
        self.assertEqual(result["position_count"], 10000)
        self.assertEqual(result["total_market_value"], 10000)
        self.assertAlmostEqual(result["concentration"]["hhi"], 1/10000, places=16)
        self.assertAlmostEqual(result["concentration"]["effective_positions"], 10000, places=9)
        json.dumps(result, allow_nan=False)


class RebalanceTests(unittest.TestCase):
    def test_exact_trade_deltas_cash_conservation_and_metrics(self):
        result = analyze_v2(request())["rebalance"]
        self.assertEqual(result["minimum_sale_notional"], 4)
        self.assertEqual(result["minimum_sale_fraction"], 0.4)
        self.assertEqual([(t["ticker"], t["sell_notional"], t["sell_shares"], t["target_market_value"])
                          for t in result["trades"]], [("A", 3.5, 3.5, 2.5), ("B", 0.5, 0.5, 2.5)])
        self.assertEqual(result["cash"]["after_market_value"], 5)
        self.assertEqual(sum(t["target_market_value"] for t in result["trades"])
                         + result["cash"]["after_market_value"], 10)
        self.assertEqual(result["post_trade_concentration"]["hhi"], 3/8)
        self.assertTrue(result["non_cash_cap_satisfied"])

    def test_minimality_by_independent_exhaustive_feasible_grid(self):
        # Enumerate all half-unit target holdings, with no implementation formula.
        feasible = []
        for a, b in itertools.product(range(13), range(7)):
            aa, bb = Fraction(a, 2), Fraction(b, 2)
            if aa/10 <= Fraction(1, 4) and bb/10 <= Fraction(1, 4):
                feasible.append(9-aa-bb)
        self.assertEqual(min(feasible), 4)
        self.assertEqual(analyze_v2(request())["rebalance"]["minimum_sale_notional"], float(min(feasible)))

    def test_zero_cap_fully_liquidates_non_cash(self):
        data = request()
        data["rebalance"]["max_non_cash_weight"] = 0
        result = analyze_v2(data)["rebalance"]
        self.assertEqual(result["minimum_sale_notional"], 9)
        self.assertEqual(result["cash"]["after_market_value"], 10)
        self.assertEqual(result["post_trade_concentration"]["hhi"], 1)
        self.assertTrue(result["non_cash_cap_satisfied"])

    def test_one_cap_requires_no_sales(self):
        data = request()
        data["rebalance"]["max_non_cash_weight"] = 1
        result = analyze_v2(data)["rebalance"]
        self.assertEqual(result["minimum_sale_notional"], 0)
        self.assertEqual(result["trades"], [])

    def test_cash_is_explicitly_exempt_tbill_is_not(self):
        data = preset_request([row("USD", 8, "cash"), row("BIL", 2, "tbill")])
        data["rebalance"] = {"max_non_cash_weight": 0.1}
        result = analyze_v2(data)["rebalance"]
        self.assertEqual([(t["ticker"], t["sell_notional"]) for t in result["trades"]], [("BIL", 1)])
        self.assertEqual(result["cash"]["after_market_value"], 9)

    def test_cash_aggregation_prevents_split_cash_diversification(self):
        data = preset_request([row("USD1", 5, "cash"), row("USD2", 5, "cash")])
        data["rebalance"] = {"max_non_cash_weight": 0.1}
        result = analyze_v2(data)
        self.assertEqual(result["concentration"]["hhi"], 0.5)
        self.assertEqual(result["rebalance"]["post_trade_concentration"]["hhi"], 1)
        self.assertEqual(result["rebalance"]["minimum_sale_notional"], 0)

    def test_non_cash_cap_does_not_promise_hhi_or_top1_remediation(self):
        data = preset_request([row(f"P{i}", 25) for i in range(4)])
        data["limits"] = {"max_hhi": 0.3, "max_top1_weight": 0.3, "max_top5_weight": 1}
        data["rebalance"] = {"max_non_cash_weight": 0.01}
        result = analyze_v2(data)
        self.assertTrue(result["concentration"]["within_supplied_limits"])
        self.assertTrue(result["rebalance"]["non_cash_cap_satisfied"])
        self.assertFalse(result["rebalance"]["post_trade_concentration"]["within_supplied_limits"])
        self.assertAlmostEqual(result["rebalance"]["post_trade_concentration"]["hhi"], 0.922)

    def test_cap_rounding_cannot_leave_a_reported_cap_breach(self):
        data = preset_request([row(value=687215411.5826758)])
        cap = 0.4706057850127875
        self.assertGreater((cap*data["holdings"][0]["price"])/data["holdings"][0]["price"], cap)
        data["rebalance"] = {"max_non_cash_weight": cap}
        result = analyze_v2(data)["rebalance"]
        self.assertLessEqual(result["trades"][0]["target_weight"], cap)
        self.assertTrue(result["non_cash_cap_satisfied"])

    def test_absent_rebalance_is_explicitly_null(self):
        self.assertIsNone(analyze_v2(preset_request([row()]))["rebalance"])

    def test_unrepresentable_positive_share_delta_is_rejected(self):
        data = preset_request([row(value=1e308)])
        data["holdings"][0]["shares"] = 5e-324
        data["rebalance"] = {"max_non_cash_weight": 0.5}
        with self.assertRaisesRegex(ContractError, "share delta"):
            analyze_v2(data)

    def test_complete_sale_retains_original_subnormal_share_count(self):
        data = preset_request([row(value=1e308)])
        data["holdings"][0]["shares"] = 5e-324
        data["rebalance"] = {"max_non_cash_weight": 0}
        result = analyze_v2(data)["rebalance"]
        self.assertEqual(result["trades"][0]["sell_shares"], 5e-324)

    def test_cash_aggregation_avoids_double_rounding_false_breach(self):
        values = [1.0000000000000002, 2.0**-53, 3*(2.0**-54)]
        data = preset_request([row("C1", values[0], "cash"), row("C2", values[1], "cash"), row("E", values[2])])
        data["limits"] = {"max_hhi": 1, "max_top1_weight": 1, "max_top5_weight": 1}
        data["rebalance"] = {"max_non_cash_weight": 0}
        expected = float(sum(Fraction.from_float(v) for v in values))
        result = analyze_v2(data)
        rb = result["rebalance"]
        self.assertEqual(expected, 1.0000000000000004)
        self.assertEqual(result["total_market_value"], expected)
        self.assertEqual(rb["cash"]["after_market_value"], expected)
        self.assertEqual(rb["cash"]["after_weight"], 1)
        self.assertEqual(rb["post_trade_concentration"]["top1_weight"], 1)
        self.assertTrue(rb["post_trade_concentration"]["within_supplied_limits"])
        self.assertEqual(rb["value_rounding_residual"], 0)
        exact_residual = (Fraction.from_float(expected)
                          - Fraction.from_float(rb["cash"]["before_market_value"])
                          - Fraction.from_float(rb["cash"]["sale_proceeds"]))
        self.assertEqual(rb["cash"]["aggregation_rounding_residual"], float(exact_residual))

    def test_rebalance_preserves_small_cash_beside_unchanged_large_asset(self):
        data = preset_request([row("CASH", 0.65, "cash"), row("EQUITY", 1e16)])
        data["rebalance"] = {"max_non_cash_weight": 1}
        result = analyze_v2(data)
        rb = result["rebalance"]
        self.assertEqual(result["total_market_value"], 1e16)
        self.assertEqual(rb["trades"], [])
        self.assertEqual(rb["cash"]["after_market_value"], 0.65)
        self.assertEqual(rb["cash"]["aggregation_rounding_residual"], 0)
        self.assertEqual(rb["value_rounding_residual"], -0.65)


class V2ValidationTests(unittest.TestCase):
    def test_invalid_numbers_rejected_without_coercion(self):
        for field in ("shares", "price"):
            for bad in (True, False, "1", None, float("nan"), float("inf"), -1, 0, 10**500):
                with self.subTest(field=field, bad=str(bad)[:20]):
                    data = preset_request([row()])
                    data["holdings"][0][field] = bad
                    with self.assertRaises(ContractError):
                        analyze_v2(data)

    def test_invalid_shocks_and_limits_rejected(self):
        for bad in (True, "0.2", None, float("nan"), float("inf"), -1.01, 1.01, 10**500):
            data = request()
            data["stress"]["shocks"][0]["shock"] = bad
            with self.assertRaises(ContractError):
                analyze_v2(data)
        for key in ("max_hhi", "max_top1_weight", "max_top5_weight", "max_non_cash_weight"):
            for bad in (True, "0.2", None, float("nan"), float("inf"), -0.01, 1.01, 10**500):
                with self.subTest(key=key, bad=str(bad)[:20]):
                    data = request()
                    data["rebalance" if key == "max_non_cash_weight" else "limits"][key] = bad
                    with self.assertRaises(ContractError):
                        analyze_v2(data)

    def test_duplicate_normalized_holdings_including_unicode_rejected(self):
        for first, second in (("A", " a "), ("ss", "ß")):
            data = preset_request([row(first), row(second)])
            with self.assertRaisesRegex(ContractError, "Duplicate"):
                analyze_v2(data)

    def test_custom_vectors_require_complete_unique_coverage(self):
        for variant in ("short", "extra", "duplicate", "unknown"):
            data = request()
            if variant == "short": data["stress"]["shocks"].pop()
            elif variant == "extra": data["stress"]["shocks"].append({"ticker": "X", "shock": 0})
            elif variant == "duplicate": data["stress"]["shocks"][1]["ticker"] = " a "
            else: data["stress"]["shocks"][1]["ticker"] = "X"
            with self.subTest(variant=variant), self.assertRaises(ContractError):
                analyze_v2(data)

    def test_unknown_fields_rejected_at_all_nested_boundaries(self):
        for level in ("root", "holding", "stress", "shock", "limits", "rebalance"):
            data = request()
            targets = {"root": data, "holding": data["holdings"][0], "stress": data["stress"],
                       "shock": data["stress"]["shocks"][0], "limits": data["limits"], "rebalance": data["rebalance"]}
            targets[level]["unknown"] = 1
            with self.subTest(level=level), self.assertRaises(ContractError):
                analyze_v2(data)

    def test_missing_required_fields_and_bad_shapes(self):
        for bad in (None, [], {}, True, 2):
            with self.subTest(root=str(bad)), self.assertRaises(ContractError):
                analyze_v2(bad)
        for field in ("holdings", "stress", "limits", "rebalance"):
            for bad in (None, [], True, 2):
                data = request()
                data[field] = bad
                with self.subTest(field=field, bad=str(bad)), self.assertRaises(ContractError):
                    analyze_v2(data)
        for field in ("ticker", "shares", "price", "asset_class"):
            data = request()
            del data["holdings"][0][field]
            with self.assertRaises(ContractError):
                analyze_v2(data)

    def test_ticker_asset_class_sector_and_name_constraints(self):
        for field, bads in (("ticker", ("", "A"*33, "<script>", None)),
                            ("sector", ("", "a"*101, 1)),
                            ("asset_class", ("Cash", "Treasury", "", None, []))):
            for bad in bads:
                data = request()
                data["holdings"][0][field] = bad
                with self.subTest(field=field, bad=str(bad)), self.assertRaises(ContractError):
                    analyze_v2(data)
        for bad in ("", " "*2, "x"*101, None, []):
            data = request()
            data["stress"]["name"] = bad
            with self.assertRaises(ContractError):
                analyze_v2(data)

    def test_unknown_or_historically_labelled_presets_rejected(self):
        for name in ("2008_GFC_EQUITY_SHOCK", "2020_LIQUIDITY_CRASH", "unknown", [], None):
            data = preset_request([row()])
            data["stress"]["name"] = name
            with self.assertRaises(ContractError):
                analyze_v2(data)

    def test_bad_mode_and_versions_rejected(self):
        for version in (2, True, "1.0", "2", None):
            data = request()
            data["schema_version"] = version
            with self.assertRaises(ContractError):
                analyze_v2(data)
        for mode in (None, "historic", [], True):
            data = request()
            data["stress"]["mode"] = mode
            with self.assertRaises(ContractError):
                analyze_v2(data)

    def test_zero_or_too_many_positions_rejected(self):
        for rows in ([], [row()] * 10001):
            with self.assertRaises(ContractError):
                analyze_v2(preset_request(rows))

    def test_product_underflow_and_overflow_rejected(self):
        for value in (1e308, 1e-300):
            data = preset_request([row(value=value)])
            data["holdings"][0]["shares"] = value
            with self.assertRaises(ContractError):
                analyze_v2(data)

    def test_aggregate_value_and_stress_overflow_rejected(self):
        with self.assertRaises(ContractError):
            analyze_v2(preset_request([row("A", 1e308), row("B", 1e308)]))
        data = preset_request([row("A", 1e308)])
        data["stress"] = {"mode": "custom", "name": "Overflow", "shocks": [{"ticker": "A", "shock": 1}]}
        with self.assertRaises(ContractError):
            analyze_v2(data)
        data = preset_request([row("A", 8e307), row("B", 8e307)])
        data["stress"] = {"mode": "custom", "name": "Overflow", "shocks": [
            {"ticker": "A", "shock": 1}, {"ticker": "B", "shock": 1}]}
        with self.assertRaises(ContractError):
            analyze_v2(data)


class V2BoundaryAndPreservationTests(unittest.TestCase):
    def cli(self, raw, module="prl_risk_component.v2"):
        return subprocess.run([sys.executable, "-m", module], cwd=ROOT,
                              input=raw, capture_output=True, timeout=20)

    def test_explicit_v2_cli_and_v1_cli_do_not_autodetect_each_other(self):
        data = json.dumps(request()).encode()
        v2 = self.cli(data)
        self.assertEqual(v2.returncode, 0, v2.stderr)
        self.assertEqual(v2.stderr, b"")
        self.assertEqual(json.loads(v2.stdout)["result"], analyze_v2(request()))
        self.assertEqual(self.cli(data, "prl_risk_component").returncode, 2)
        legacy = (ROOT/"examples/two_positions.json").read_bytes()
        self.assertEqual(self.cli(legacy).returncode, 2)
        old = self.cli(legacy, "prl_risk_component")
        self.assertEqual(old.returncode, 0)
        self.assertEqual(json.loads(old.stdout)["result"]["component_version"], "0.1.1")
        self.assertEqual(__version__, "0.3.0")

    def test_exact_one_mib_is_accepted_larger_rejected(self):
        valid = json.dumps(request()).encode()
        exact = valid + b" "*(1_048_576-len(valid))
        accepted = self.cli(exact)
        self.assertEqual(accepted.returncode, 0, accepted.stderr)
        rejected = self.cli(exact+b" ")
        self.assertEqual(rejected.returncode, 2)
        self.assertIn("exceeds", json.loads(rejected.stdout)["error"])
        self.assertEqual(rejected.stderr, b"")

    def test_duplicate_nonfinite_deep_and_giant_integer_json_are_structured(self):
        cases = [b'{"x":1,"x":2}', b'{"x":NaN}', b'{"x":Infinity}', b"9"*5000,
                 b"["*2000+b"0"+b"]"*2000, b"\xff", b"{", b"null"]
        for raw in cases:
            with self.subTest(case=raw[:25]):
                result = self.cli(raw)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(json.loads(result.stdout)["status"], "INVALID_INPUT")
                self.assertEqual(result.stderr, b"")

    def test_large_exponent_json_rejected_without_traceback(self):
        raw = json.dumps(request()).replace('"shares": 6', '"shares": 1e999').encode()
        result = self.cli(raw)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stdout)["status"], "INVALID_INPUT")
        self.assertEqual(result.stderr, b"")

    def test_frozen_v1_source_and_tests_stay_byte_identical(self):
        expected = {
            "prl_risk_component/_core.py": "fd49863e6ff939834351457f00c615178a703b11c5c8ffc9f789426f69cb0f02",
            "prl_risk_component/contract.py": "666343de0fd728cdbff29834f18014d15da0d29bdb720c440a7914646c876166",
            "prl_risk_component/__main__.py": "97a661e1bc419e1cd5cc4188dad303088ef6406dd8124b26e91a666bf9edf471",
            "tests/test_component_contract.py": "e8c594b7eaefd10bed8cbb93146d56a66be114497652ec314c4fd3d637e3165b",
        }
        for path, digest in expected.items():
            with self.subTest(path=path):
                self.assertEqual(hashlib.sha256((ROOT/path).read_bytes()).hexdigest(), digest)


if __name__ == "__main__":
    unittest.main()
