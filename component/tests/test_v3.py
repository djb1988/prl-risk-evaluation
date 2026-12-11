"""Exact household/lot oracles, bounded contracts, and legacy preservation."""
import copy
from fractions import Fraction
import hashlib
import itertools
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from prl_risk_component import (ContractError, __version__, aggregate_household_holdings,
                                analyze_v3, remediate_cap_tax_aware)


def lot(lot_id="L1", ticker="AAA", shares="1", price="10", basis="5", period="long_term", kind="equity"):
    return {"lot_id": lot_id, "ticker": ticker, "shares": shares, "price": price,
            "cost_basis_per_share": basis, "holding_period": period, "asset_class": kind}


def account(account_id="A1", category="taxable", lots=None):
    return {"account_id": account_id, "category": category, "lots": [lot()] if lots is None else lots}


def request(accounts=None, cap="0.25"):
    return {"schema_version": "3.0", "accounts": [account()] if accounts is None else accounts,
            "max_non_cash_weight": cap}


def fixture():
    return json.loads((ROOT/"examples/v3_household.json").read_text())


class HouseholdExactTests(unittest.TestCase):
    def test_demo_rollup_matches_independent_rational_oracles(self):
        data = fixture()
        original = copy.deepcopy(data)
        result = analyze_v3(data)
        hh = result["household"]
        self.assertEqual(hh["account_count"], 2)
        self.assertEqual(hh["lot_count"], 6)
        self.assertEqual(hh["ticker_count"], 2)
        self.assertEqual(Fraction(hh["total_market_value"]), 200)
        self.assertEqual(Fraction(hh["cash_value"]), 80)
        self.assertEqual(Fraction(hh["concentration"]["hhi"]), Fraction(120, 200)**2 + Fraction(80, 200)**2)
        self.assertEqual(Fraction(hh["concentration"]["effective_positions"]), Fraction(25, 13))
        self.assertEqual(hh["cap_breaches"], [{"ticker": "AAA", "weight": "3/5", "minimum_sale_notional": "70"}])
        self.assertEqual(data, original)

    def test_duplicate_tickers_across_accounts_and_lots_are_aggregated(self):
        accounts = [account("A", lots=[lot("L1", " aaa ", "2", "4", "3"), lot("L2", "AAA", "3", "4.00000000", "1")]),
                    account("B", lots=[lot("L1", "aaa", "5", "4.0", "2")])]
        result = aggregate_household_holdings(accounts)
        self.assertEqual(len(result["holdings"]), 1)
        self.assertEqual(result["holdings"][0]["shares"], "10")
        self.assertEqual(result["holdings"][0]["market_value"], "40")
        self.assertEqual(result["holdings"][0]["account_count"], 2)
        self.assertEqual(result["holdings"][0]["lot_count"], 3)
        self.assertIsNone(result["max_non_cash_weight"])

    def test_household_weight_is_account_value_weighted_average(self):
        accounts = [account("A", lots=[lot("L1", "AAA", "1", "10"), lot("L2", "BBB", "1", "10")]),
                    account("B", lots=[lot("L1", "AAA", "1", "10"), lot("L2", "BBB", "3", "10")])]
        hh = aggregate_household_holdings(accounts, "0.50")
        weights = {row["ticker"]: Fraction(row["weight"]) for row in hh["holdings"]}
        self.assertEqual(weights["AAA"], (20*Fraction(1, 2)+40*Fraction(1, 4))/60)
        self.assertLessEqual(weights["AAA"], Fraction(1, 2))
        self.assertEqual([row["ticker"] for row in hh["cap_breaches"]], ["BBB"])

    def test_all_cash_identifiers_form_one_concentration_bucket(self):
        data = request([account(lots=[lot("C1", "USD1", "1", "5", "5", "not_applicable", "cash"),
                                     lot("C2", "USD2", "1", "5", "5", "not_applicable", "cash")])])
        result = analyze_v3(data)
        self.assertEqual(result["household"]["ticker_count"], 2)
        self.assertEqual(result["household"]["concentration"]["hhi"], "1")
        self.assertEqual(result["remediation"]["trades"], [])
        self.assertEqual(result["remediation"]["minimum_sale_notional"], "0")

    def test_small_cash_and_decimal_value_survive_exactly(self):
        data = request([account(lots=[lot("E", price="10000000000000000", basis="0"),
                                     lot("C", "USD", "0.65", "1", "1", "not_applicable", "cash")])], "1")
        result = analyze_v3(data)
        expected = Fraction(10**16) + Fraction(65, 100)
        self.assertEqual(Fraction(result["household"]["total_market_value"]), expected)
        self.assertEqual(Fraction(result["remediation"]["cash_by_account"][0]["ending_cash_value"]), Fraction(13, 20))
        self.assertTrue(result["remediation"]["exact_value_conservation"])

    def test_minimum_decimal_products_do_not_underflow(self):
        result = analyze_v3(request([account(lots=[lot(shares="0.00000001", price="0.00000001", basis="0")])], "0"))
        self.assertEqual(Fraction(result["household"]["total_market_value"]), Fraction(1, 10**16))
        self.assertEqual(Fraction(result["remediation"]["trades"][0]["sell_shares"]), Fraction(1, 10**8))
        self.assertEqual(result["remediation"]["post_trade_concentration"]["hhi"], "1")

    def test_largest_decimal_products_and_tiny_cash_do_not_cancel(self):
        maximum = "999999999999999999.99999999"
        data = request([account(lots=[lot(shares=maximum, price=maximum, basis="0"),
                                     lot("C", "USD", "0.00000001", "0.00000001", "0", "not_applicable", "cash")])], "1")
        result = analyze_v3(data)
        self.assertEqual(Fraction(result["household"]["total_market_value"]), Fraction(maximum)**2 + Fraction(1, 10**16))
        json.dumps(result, allow_nan=False)

    def test_input_permutation_and_normalization_do_not_change_output(self):
        data = fixture()
        expected = analyze_v3(data)
        data["accounts"].reverse()
        for item in data["accounts"]:
            item["account_id"] = " " + item["account_id"].lower() + " "
            item["lots"].reverse()
            for entry in item["lots"]:
                entry["ticker"] = entry["ticker"].lower()
                entry["lot_id"] = entry["lot_id"].lower()
        self.assertEqual(analyze_v3(data), expected)

    def test_ten_thousand_lots_and_one_thousand_accounts_boundaries(self):
        accounts = [account(f"A{i}", lots=[lot(f"L{j}", price="1", basis="1") for j in range(10)]) for i in range(1000)]
        result = aggregate_household_holdings(accounts)
        self.assertEqual(result["account_count"], 1000)
        self.assertEqual(result["lot_count"], 10000)
        self.assertEqual(result["total_market_value"], "10000")
        self.assertEqual(result["holdings"][0]["account_count"], 1000)


class TaxLotPolicyTests(unittest.TestCase):
    def test_demo_priority_and_gain_comparison_are_exact(self):
        plan = analyze_v3(fixture())["remediation"]
        self.assertEqual([(x["lot_id"], x["sell_notional"]) for x in plan["trades"]], [("P1", "20"), ("L1", "20"), ("L2", "30")])
        self.assertEqual(plan["minimum_sale_notional"], "70")
        comparison = plan["comparison"]
        self.assertEqual(comparison["policy_economic_realized_gain"], "11")
        self.assertEqual(comparison["policy_taxable_category_gain_proxy"], "-1")
        # Proportional sales take 7/12 of every AAA lot's gain.
        self.assertEqual(Fraction(comparison["pro_rata_economic_realized_gain"]), Fraction(7, 12)*(12-4+3+15+2))
        self.assertEqual(Fraction(comparison["pro_rata_taxable_category_gain_proxy"]), Fraction(7, 12)*(-4+3+15+2))
        self.assertEqual(Fraction(comparison["hypothetical_gain_proxy_difference"]), Fraction(31, 3))

    def test_fractional_share_and_basis_are_not_rounded(self):
        data = request([account(lots=[lot(price="3", basis="1"),
                                     lot("C", "USD", "1", "1", "1", "not_applicable", "cash")])], "0.50")
        trade = analyze_v3(data)["remediation"]["trades"][0]
        self.assertEqual(trade["sell_notional"], "1")
        self.assertEqual(trade["sell_shares"], "1/3")
        self.assertEqual(trade["basis_allocated"], "1/3")
        self.assertEqual(trade["economic_realized_gain"], "2/3")

    def test_exhaustive_within_tier_lowest_gain_allocation(self):
        bases = [0, 1, 3]
        data = request([account(lots=[lot(str(i), price="4", basis=str(b)) for i, b in enumerate(bases)])], "0.50")
        candidates = []
        for sales in itertools.product(range(5), repeat=3):
            if sum(sales) == 6:
                candidates.append((sum(Fraction(s)*(4-b)/4 for s, b in zip(sales, bases)), sales))
        expected_gain, expected_sales = min(candidates)
        plan = analyze_v3(data)["remediation"]
        observed = {int(t["lot_id"]): Fraction(t["sell_notional"]) for t in plan["trades"]}
        self.assertEqual(tuple(observed.get(i, 0) for i in range(3)), expected_sales)
        self.assertEqual(Fraction(plan["comparison"]["policy_taxable_category_gain_proxy"]), expected_gain)
        self.assertEqual(expected_gain, Fraction(5, 2))

    def test_exhaustive_tier_priority_and_minimum_notional(self):
        data = request([account("P", "tax_exempt", [lot("P", price="2", basis="0")]),
                        account("T", lots=[lot("L", price="2", basis="3"), lot("G", price="2", basis="1"),
                                            lot("S", price="2", basis="1", period="short_term")])], "0.50")
        feasible = []
        for sales in itertools.product(range(3), repeat=4):
            if 8-sum(sales) <= 4:
                feasible.append(((sum(sales), *(-v for v in sales)), sales))
        _, expected_sales = min(feasible)
        plan = analyze_v3(data)["remediation"]
        observed = {trade["lot_id"]: Fraction(trade["sell_notional"]) for trade in plan["trades"]}
        self.assertEqual(tuple(observed.get(name, 0) for name in ("P", "L", "G", "S")), expected_sales)
        self.assertEqual(plan["minimum_sale_notional"], "4")

    def test_long_term_precedes_short_term_even_when_short_has_lower_gain(self):
        data = request([account(lots=[lot("LONG", basis="0"), lot("SHORT", basis="9", period="short_term")])], "0.75")
        plan = analyze_v3(data)["remediation"]
        self.assertEqual([t["lot_id"] for t in plan["trades"]], ["LONG"])
        self.assertEqual(plan["comparison"]["policy_taxable_category_gain_proxy"], "5")

    def test_policy_difference_can_be_negative_and_is_not_tax_savings(self):
        data = request([account("P", "tax_deferred", [lot("P", basis="0")]),
                        account("T", lots=[lot("LOSS", basis="20")])], "0.50")
        result = analyze_v3(data)
        comparison = result["remediation"]["comparison"]
        self.assertEqual(comparison["policy_economic_realized_gain"], "10")
        self.assertEqual(comparison["policy_taxable_category_gain_proxy"], "0")
        self.assertEqual(comparison["hypothetical_gain_proxy_difference"], "-5")
        self.assertTrue(any("not a global" in value for value in result["limitations"]))
        self.assertTrue(any("Wash-sale" in value for value in result["limitations"]))

    def test_proceeds_stay_in_source_account_and_exact_value_is_conserved(self):
        result = analyze_v3(fixture())
        balances = {entry["account_id"]: entry for entry in result["remediation"]["cash_by_account"]}
        self.assertEqual(balances["PRIORITY"]["ending_cash_value"], "20")
        self.assertEqual(balances["TAXABLE"]["ending_cash_value"], "130")
        self.assertEqual(sum(Fraction(v["ending_cash_value"]) for v in balances.values())+50, 200)
        self.assertEqual(result["remediation"]["post_trade_concentration"]["hhi"], "5/8")

    def test_equal_basis_ties_use_normalized_account_then_lot_ids(self):
        data = request([account("B", lots=[lot("B")]), account("A", lots=[lot("Y"), lot("X")])], "0.75")
        trade = analyze_v3(data)["remediation"]["trades"][0]
        self.assertEqual((trade["account_id"], trade["lot_id"]), ("A", "X"))

    def test_zero_cap_liquidates_non_cash_and_one_cap_is_noop(self):
        for cap, expected in (("0", "120"), ("1", "0")):
            with self.subTest(cap=cap):
                data = fixture(); data["max_non_cash_weight"] = cap
                result = analyze_v3(data)["remediation"]
                self.assertEqual(result["minimum_sale_notional"], expected)
                self.assertTrue(result["cap_satisfied"])
                self.assertTrue(result["exact_value_conservation"])

    def test_tbill_is_capped_and_ticker_does_not_infer_cash(self):
        data = request([account(lots=[lot("B", "BIL", "1", "10", "10", kind="tbill"),
                                     lot("E", "CASH", "1", "10", "10", kind="equity")])], "0.25")
        plan = analyze_v3(data)["remediation"]
        self.assertEqual({t["ticker"] for t in plan["trades"]}, {"BIL", "CASH"})
        self.assertEqual(plan["minimum_sale_notional"], "10")

    def test_public_helper_results_match_combined_api(self):
        data = fixture(); result = analyze_v3(data)
        self.assertEqual(aggregate_household_holdings(data["accounts"], data["max_non_cash_weight"]), result["household"])
        self.assertEqual(remediate_cap_tax_aware(data["accounts"], data["max_non_cash_weight"]), result["remediation"])


class V3ValidationTests(unittest.TestCase):
    def test_numeric_strings_are_strict_and_never_float_coerced(self):
        bads = [True, False, 1, 1.0, None, float("nan"), float("inf"), "NaN", "Infinity", "1e3",
                "01", ".1", "-1", "+1", " 1", "1 ", "1.000000001", "1000000000000000000", "9"*5000]
        for field in ("shares", "price", "cost_basis_per_share"):
            for bad in bads:
                with self.subTest(field=field, bad=str(bad)[:30]):
                    data = request(); data["accounts"][0]["lots"][0][field] = bad
                    with self.assertRaises(ContractError): analyze_v3(data)
        for field in ("shares", "price"):
            data=request();data["accounts"][0]["lots"][0][field]="0"
            with self.assertRaises(ContractError): analyze_v3(data)

    def test_cap_bounds_and_explicit_v3_version(self):
        for bad in (None, True, 0.2, "-0.1", "1.00000001", "0.000000001"):
            data=request();data["max_non_cash_weight"]=bad
            with self.subTest(cap=str(bad)), self.assertRaises(ContractError): analyze_v3(data)
        for bad in (3, True, "1.0", "2.0", "3", None):
            data=request();data["schema_version"]=bad
            with self.assertRaises(ContractError): analyze_v3(data)

    def test_required_keys_shapes_and_unknown_fields(self):
        for bad in (None, [], {}, True):
            with self.assertRaises(ContractError): analyze_v3(bad)
        for level in ("root", "account", "lot"):
            data=request(); target=data if level=="root" else data["accounts"][0] if level=="account" else data["accounts"][0]["lots"][0]
            target["unknown"]=1
            with self.assertRaises(ContractError): analyze_v3(data)
        for key in lot():
            data=request();del data["accounts"][0]["lots"][0][key]
            with self.subTest(missing=key), self.assertRaises(ContractError): analyze_v3(data)
        for field,bad in (("accounts",[]),("accounts",{}),("accounts",None)):
            data=request();data[field]=bad
            with self.assertRaises(ContractError): analyze_v3(data)

    def test_account_and_lot_count_limits(self):
        for accounts in ([account(lots=[])], [account()] * 1001, [account(lots=[lot()] * 10001)]):
            with self.assertRaises(ContractError): analyze_v3(request(accounts))

    def test_duplicate_account_and_account_local_lot_ids_rejected(self):
        for accounts in ([account(" a "), account("A")], [account("ß"), account("SS")],
                         [account(lots=[lot("x"),lot(" X ")])]):
            with self.assertRaisesRegex(ContractError, "Duplicate"): analyze_v3(request(accounts))
        self.assertEqual(aggregate_household_holdings([account("A"),account("B")])["lot_count"], 2)

    def test_identifier_class_category_and_period_validation(self):
        for key,bads in (("account_id",["", "A"*65, "a/b", None]), ("category",["IRA", "Taxable", "", None])):
            for bad in bads:
                data=request();data["accounts"][0][key]=bad
                with self.assertRaises(ContractError): analyze_v3(data)
        for key,bads in (("ticker",["", "A"*33, "<x>", None]), ("lot_id",["", "A"*65, None]),
                         ("asset_class",["Cash", "stock", None, []]), ("holding_period",["not_applicable", "unknown", None])):
            for bad in bads:
                data=request();data["accounts"][0]["lots"][0][key]=bad
                with self.assertRaises(ContractError): analyze_v3(data)
        with self.assertRaises(ContractError): analyze_v3(request([account(lots=[lot(kind="cash")])]))

    def test_inconsistent_price_or_class_for_same_ticker_is_rejected(self):
        for changed in (lot("L2",price="11"),lot("L2",kind="bond")):
            with self.assertRaisesRegex(ContractError,"one price"): analyze_v3(request([account(lots=[lot(),changed])]))

    def test_extreme_rational_complexity_has_a_bounded_rejection(self):
        primes=[]; candidate=2
        while len(primes)<1000:
            if all(candidate % p for p in primes if p*p<=candidate): primes.append(candidate)
            candidate+=1
        accounts=[account(lots=[lot(f"L{i}",f"P{i}",price=str(p),basis="1") for i,p in enumerate(primes)])]
        with self.assertRaisesRegex(ContractError,"complexity"): analyze_v3(request(accounts,"0.00000001"))


class V3CliAndPreservationTests(unittest.TestCase):
    def cli(self, raw, module="prl_risk_component.v3"):
        return subprocess.run([sys.executable,"-m",module],input=raw,cwd=ROOT,capture_output=True,timeout=20)

    def test_explicit_cli_matches_api_and_rejects_other_versions(self):
        data=fixture();p=self.cli(json.dumps(data).encode())
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertEqual(p.stderr,b"")
        self.assertEqual(json.loads(p.stdout),{"status":"OK","result":analyze_v3(data)})
        for module in ("prl_risk_component","prl_risk_component.v2"):
            self.assertEqual(self.cli(json.dumps(data).encode(),module).returncode,2)
        self.assertEqual(self.cli((ROOT/"examples/v2_custom.json").read_bytes()).returncode,2)
        self.assertEqual(__version__,"0.3.0")

    def test_four_mib_boundary_is_exact(self):
        raw=json.dumps(fixture()).encode();raw+=b" "*(4194304-len(raw))
        accepted=self.cli(raw);rejected=self.cli(raw+b" ")
        self.assertEqual(accepted.returncode,0,accepted.stderr)
        self.assertEqual(rejected.returncode,2)
        self.assertIn("exceeds",json.loads(rejected.stdout)["error"])
        self.assertEqual(rejected.stderr,b"")

    def test_invalid_json_is_structured_without_tracebacks(self):
        for raw in (b'{"a":1,"a":2}',b'{"a":NaN}',b'{"a":Infinity}',b"9"*5000,b"["*2000+b"0"+b"]"*2000,b"\xff",b"{"):
            with self.subTest(raw=raw[:20]):
                p=self.cli(raw);self.assertEqual(p.returncode,2)
                self.assertEqual(json.loads(p.stdout)["status"],"INVALID_INPUT")
                self.assertEqual(p.stderr,b"")

    def test_legacy_cli_response_bytes_are_unchanged(self):
        for module,name,digest in (
            ("prl_risk_component","two_positions.json","cde841fdbe7a9fdd869c18f2d9dc973c664f3882a2162b7ff7a3caed5618d17a"),
            ("prl_risk_component.v2","v2_custom.json","9e7883e8bda7ed2bb21fb342ccf736fd7869088204d6d7c81d97a25307cce8b5")):
            p=self.cli((ROOT/"examples"/name).read_bytes(),module)
            self.assertEqual(p.returncode,0,p.stderr)
            self.assertEqual(hashlib.sha256(p.stdout).hexdigest(),digest)

    def test_legacy_source_and_all_behavioral_assertions_are_preserved(self):
        expected={
            "prl_risk_component/__main__.py":"97a661e1bc419e1cd5cc4188dad303088ef6406dd8124b26e91a666bf9edf471",
            "prl_risk_component/_core.py":"fd49863e6ff939834351457f00c615178a703b11c5c8ffc9f789426f69cb0f02",
            "prl_risk_component/concentration.py":"9af642b44d9877d2a5448d5077ae90f9bac7fe4946e54c89176ff92b778a8e27",
            "prl_risk_component/contract.py":"666343de0fd728cdbff29834f18014d15da0d29bdb720c440a7914646c876166",
            "prl_risk_component/rebalance.py":"c4b82e0c24a708f8f872deb0ed8e3edb690e2617c9846763b3ea3171645ae84f",
            "prl_risk_component/stress.py":"c8083ebc0522b6ff09b64708e8a9ee57a16ac6894d5e688a4212906a29c1b2a7",
            "prl_risk_component/v2.py":"d64b84e9b3ae8b627ce60514bde914781718059d040ae2d956cf22c04354509f",
            "tests/test_component_contract.py":"e8c594b7eaefd10bed8cbb93146d56a66be114497652ec314c4fd3d637e3165b",
        }
        for path,digest in expected.items():
            with self.subTest(path=path): self.assertEqual(hashlib.sha256((ROOT/path).read_bytes()).hexdigest(),digest)
        test=(ROOT/"tests/test_v2.py").read_bytes()
        before=test.replace(b'self.assertEqual(__version__, "0.3.0")',b'self.assertEqual(__version__, "0.2.0")')
        self.assertNotEqual(test,before)
        self.assertEqual(hashlib.sha256(before).hexdigest(),"1406157115033f453cb70a53a3e8af261a71ac7b4dccb5ae509d7ab9d98f71a8")


if __name__=="__main__": unittest.main()
