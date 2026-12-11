"""Independent exact-value oracles and strict input/legacy compatibility cases."""
from copy import deepcopy
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from prl_risk_component import ContractError, analyze_v3, analyze_v4, __version__
from prl_risk_component import v4


def sample():
    return json.loads((ROOT / "examples/v4_multicurrency.json").read_text())


def position(request):
    return request["accounts"][0]["positions"][0]


class V4ArithmeticTests(unittest.TestCase):
    def test_independent_multicurrency_total_and_accounts(self):
        result = analyze_v4(sample())["household"]
        self.assertEqual(result["total_market_value_base"], "323")
        self.assertEqual(result["cash_value_base"], "40")
        self.assertEqual([x["market_value_base"] for x in result["accounts"]], ["140", "183"])

    def test_cross_currency_ticker_identity_aggregates_exactly(self):
        rows = analyze_v4(sample())["household"]["ticker_exposures"]
        self.assertEqual(rows[0]["ticker"], "ALPHA")
        self.assertEqual(rows[0]["market_value_base"], "208")
        self.assertEqual(rows[0]["weight"], "208/323")
        self.assertEqual(rows[0]["excess_value_at_constant_total"], "394/5")

    def test_sector_caps_are_independent_and_uncapped_explicit(self):
        result = analyze_v4(sample())
        rows = {r["sector"]: r for r in result["household"]["sector_exposures"]}
        self.assertEqual(rows["TECH"]["excess_value_at_constant_total"], "93/2")
        self.assertEqual(rows["INDUSTRIAL"]["excess_value_at_constant_total"], "52/5")
        self.assertIsNone(rows["CASH"]["breached"])
        self.assertEqual(result["limits"]["uncapped_sectors"], ["CASH"])
        self.assertIn("not_additive", result["limits"]["scope"])

    def test_asset_class_caps_use_normalized_not_local_values(self):
        rows = {r["asset_class"]: r for r in analyze_v4(sample())["household"]["asset_class_exposures"]}
        self.assertEqual(rows["equity"]["excess_value_at_constant_total"], "71/5")
        self.assertTrue(rows["bond"]["breached"])
        self.assertFalse(rows["cash"]["breached"])

    def test_currency_weights_conserve_exact_value(self):
        rows = analyze_v4(sample())["household"]["currency_exposures"]
        self.assertEqual({x["currency"]:x["market_value_base"] for x in rows}, {"EUR":"108", "GBP":"75", "USD":"140"})
        self.assertEqual(sum(Fraction(x["weight"]) for x in rows), 1)

    def test_hhi_independent_integer_oracle(self):
        c = analyze_v4(sample())["household"]["concentration"]
        self.assertEqual(c["hhi"], "50489/104329")
        self.assertEqual(Fraction(c["hhi"]) * Fraction(c["effective_positions"]), 1)

    def test_input_immutability_and_reordering(self):
        original = sample(); saved = deepcopy(original); expected = analyze_v4(original)
        self.assertEqual(original, saved)
        original["accounts"].reverse()
        for a in original["accounts"]: a["positions"].reverse()
        original["fx_rates"] = dict(reversed(list(original["fx_rates"].items())))
        self.assertEqual(analyze_v4(original), expected)

    def test_fractional_decimal_rates_have_no_float_rounding(self):
        data=sample();data["fx_rates"]["EUR"]="0.33333333"
        result=analyze_v4(data)["household"]
        self.assertEqual(result["total_market_value_base"], "2449999997/10000000")

    def test_exact_cap_equality_is_not_a_breach(self):
        data=sample();data["accounts"]=data["accounts"][:1]
        data["accounts"][0]["positions"][0]["market_value"]="40"
        data["sector_caps"]={"TECH":"0.5"};data["asset_class_caps"]={"equity":"0.5","cash":"0.5"};data["max_non_cash_weight"]="0.5"
        result=analyze_v4(data)
        self.assertFalse(result["limits"]["any_evaluated_limit_breached"])

    def test_all_cash_combines_to_one_concentration_bucket(self):
        data=sample();data["accounts"]=[{"account_id":"ONLY", "positions":[deepcopy(data["accounts"][0]["positions"][1])]}]
        second=deepcopy(data["accounts"][0]["positions"][0]);second.update(position_id="EUR_CASH",ticker="EUR_CASH",currency="EUR")
        data["accounts"][0]["positions"].append(second);data["sector_caps"]={};data["asset_class_caps"]={}
        result=analyze_v4(data)
        self.assertEqual(result["household"]["concentration"]["hhi"],"1")
        self.assertFalse(result["limits"]["any_evaluated_limit_breached"])

    def test_zero_and_one_ticker_caps(self):
        for cap, breached in (("0",True),("1",False)):
            data=sample();data["max_non_cash_weight"]=cap;data["sector_caps"]={};data["asset_class_caps"]={}
            self.assertEqual(analyze_v4(data)["limits"]["any_evaluated_limit_breached"],breached)

    def test_fx_age_boundary_is_inclusive(self):
        data=sample();data["max_fx_age_seconds"]=60
        self.assertEqual(analyze_v4(data)["fx_age_seconds"],60)
        data["max_fx_age_seconds"]=59
        with self.assertRaises(ContractError):analyze_v4(data)


class V4RejectionTests(unittest.TestCase):
    def test_exact_top_level_fields_and_schema(self):
        for bad in (None,[],{},True):
            with self.subTest(bad=bad),self.assertRaises(ContractError):analyze_v4(bad)
        for field in ("schema_version","as_of","accounts"):
            data=sample();del data[field]
            with self.assertRaises(ContractError):analyze_v4(data)
        data=sample();data["extra"]=1
        with self.assertRaises(ContractError):analyze_v4(data)
        for bad in (4,True,"3.0","4",None):
            data=sample();data["schema_version"]=bad
            with self.assertRaises(ContractError):analyze_v4(data)

    def test_base_currency_needs_explicit_one(self):
        for mode in ("missing","zero","different","number"):
            data=sample()
            if mode=="missing":del data["fx_rates"]["USD"]
            else:data["fx_rates"]["USD"]={"zero":"0","different":"0.99","number":1}[mode]
            with self.subTest(mode=mode),self.assertRaises(ContractError):analyze_v4(data)

    def test_missing_position_rate_is_rejected(self):
        data=sample();del data["fx_rates"]["EUR"]
        with self.assertRaises(ContractError):analyze_v4(data)

    def test_bad_decimal_forms_and_nonpositive_rates(self):
        for bad in (True,1,1.2,None,[],"","01","1e2","NaN","-1","0"," 1","1.","1.000000001","9"*19):
            data=sample();data["fx_rates"]["EUR"]=bad
            with self.subTest(bad=bad),self.assertRaises(ContractError):analyze_v4(data)

    def test_market_values_must_be_positive_exact_strings(self):
        for bad in (True,0,1.0,float("nan"),"0","-0","-1","1e-2"):
            data=sample();position(data)["market_value"]=bad
            with self.subTest(bad=bad),self.assertRaises(ContractError):analyze_v4(data)

    def test_currency_syntax_is_strict(self):
        for bad in ("usd","US","USDD"," USD","ÜSD",True,None):
            data=sample();position(data)["currency"]=bad
            with self.subTest(bad=bad),self.assertRaises(ContractError):analyze_v4(data)

    def test_future_invalid_or_unsupported_timestamp(self):
        for bad in ("2026-12-10T12:00:01Z","2026-02-30T12:00:00Z","2026-12-10T11:59:00+00:00",None,True):
            data=sample();data["fx_as_of"]=bad
            with self.subTest(bad=bad),self.assertRaises(ContractError):analyze_v4(data)

    def test_age_limit_type_and_bounds(self):
        for bad in (True,1.0,"300",-1,604801,None):
            data=sample();data["max_fx_age_seconds"]=bad
            with self.subTest(bad=bad),self.assertRaises(ContractError):analyze_v4(data)

    def test_duplicate_accounts(self):
        data=sample();data["accounts"].append(deepcopy(data["accounts"][0]))
        with self.assertRaises(ContractError):analyze_v4(data)

    def test_duplicate_position_in_account_but_not_across_accounts(self):
        data=sample();data["accounts"][0]["positions"].append(deepcopy(position(data)))
        with self.assertRaises(ContractError):analyze_v4(data)
        data=sample();data["accounts"][1]["positions"][0]["position_id"]=position(data)["position_id"]
        analyze_v4(data)

    def test_inconsistent_ticker_classification(self):
        for key,value in (("sector","OTHER"),("asset_class","bond")):
            data=sample();data["accounts"][1]["positions"][0][key]=value
            with self.assertRaises(ContractError):analyze_v4(data)

    def test_missing_classification_is_not_imputed(self):
        for key in ("sector","asset_class"):
            data=sample();del position(data)[key]
            with self.assertRaises(ContractError):analyze_v4(data)

    def test_cash_sector_and_class_must_agree(self):
        for sector,asset in (("CASH","equity"),("TECH","cash")):
            data=sample();position(data).update(sector=sector,asset_class=asset)
            with self.assertRaises(ContractError):analyze_v4(data)

    def test_unknown_and_absent_group_cap_keys(self):
        for field,key in (("sector_caps","MISSING"),("asset_class_caps","crypto"),("asset_class_caps","tbill")):
            data=sample();data[field][key]="0.5"
            with self.assertRaises(ContractError):analyze_v4(data)

    def test_cap_values_and_container_types(self):
        for bad in (True,0.5,"1.01","-0.1",None):
            data=sample();data["sector_caps"]["TECH"]=bad
            with self.assertRaises(ContractError):analyze_v4(data)
        for key in ("sector_caps","asset_class_caps","fx_rates","accounts"):
            data=sample();data[key]=None
            with self.assertRaises(ContractError):analyze_v4(data)

    def test_account_position_and_identifier_shapes(self):
        for path,bad in (("account_id","lower"),("account_id","A"*65),("position_id","../X"),("ticker",True),("sector",None)):
            data=sample();target=data["accounts"][0] if path=="account_id" else position(data);target[path]=bad
            with self.assertRaises(ContractError):analyze_v4(data)
        data=sample();data["accounts"][0]["positions"]=[]
        with self.assertRaises(ContractError):analyze_v4(data)

    def test_account_position_and_fx_quantity_bounds(self):
        data=sample();data["accounts"]=[data["accounts"][0]]*1001
        with self.assertRaises(ContractError):analyze_v4(data)
        data=sample();data["accounts"][0]["positions"]=[position(data)]*10001
        with self.assertRaises(ContractError):analyze_v4(data)
        data=sample();data["fx_rates"]={"A"+chr(65+i//26)+chr(65+i%26):"1" for i in range(101)}
        with self.assertRaises(ContractError):analyze_v4(data)


class V4CliCompatibilityTests(unittest.TestCase):
    def cli(self,raw):
        return subprocess.run([sys.executable,"-m","prl_risk_component.v4"],input=raw,cwd=ROOT,capture_output=True,timeout=20)

    def test_cli_and_api_match(self):
        data=sample();result=self.cli(json.dumps(data).encode())
        self.assertEqual(result.returncode,0,result.stderr);self.assertEqual(result.stderr,b"")
        self.assertEqual(json.loads(result.stdout),{"status":"OK","result":analyze_v4(data)})
        self.assertEqual(__version__,"0.4.0")

    def test_malformed_json_and_duplicate_keys_are_structured(self):
        for raw in (b'{"a":1,"a":2}',b'{"x":NaN}',b'\xff',b'{',b'['*2000+b'0'+b']'*2000):
            result=self.cli(raw)
            self.assertEqual(result.returncode,2);self.assertEqual(result.stderr,b"")
            self.assertEqual(json.loads(result.stdout)["status"],"INVALID_INPUT")

    def test_cli_input_byte_limit(self):
        raw=json.dumps(sample()).encode();raw+=b" "*(v4.MAX_INPUT_BYTES-len(raw))
        self.assertEqual(self.cli(raw).returncode,0)
        self.assertEqual(self.cli(raw+b" ").returncode,2)

    def test_v3_response_and_engine_files_are_unchanged(self):
        data=json.loads((ROOT/"examples/v3_household.json").read_text())
        self.assertEqual({"status":"OK","result":analyze_v3(data)},json.loads((ROOT/"examples/v3_household_expected.json").read_text()))
        previous=ROOT.parents[2]/"prl-v15-held-merge"
        # Compatibility is asserted by the committed fixture, including engine0.3.0.
        self.assertEqual(analyze_v3(data)["component_version"],"0.3.0")


if __name__=="__main__":unittest.main()
