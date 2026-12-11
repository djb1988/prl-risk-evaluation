"""Independent monetary oracles, group overlap, strict contract and CLI tests."""
from copy import deepcopy
from fractions import Fraction
import json
from pathlib import Path
import random
import subprocess
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from prl_treasury_concentration import TreasuryError, analyze, __version__
from prl_treasury_concentration import checker


def sample():
    return json.loads((ROOT/'examples/treasury_limits.json').read_text())


def first(data):return data['exposures'][0]


class TreasuryArithmeticTests(unittest.TestCase):
    def test_exact_gross_total_and_counts(self):
        result=analyze(sample())
        self.assertEqual(result['gross_exposure_base'],'450')
        self.assertEqual((result['exposure_count'],result['account_count'],result['counterparty_count'],result['group_count']),(4,4,3,2))

    def test_multiple_currency_accounts_aggregate_one_counterparty(self):
        row=analyze(sample())['counterparty_exposures'][0]
        self.assertEqual(row['counterparty_id'],'BANK_A');self.assertEqual(row['gross_exposure_base'],'220')
        self.assertEqual(row['weight'],'22/45')

    def test_weight_limit_can_be_tighter_than_absolute_limit(self):
        row=analyze(sample())['counterparty_exposures'][0]
        self.assertEqual(row['maximum_permitted_value_at_current_total'],'180')
        self.assertEqual(row['minimum_reallocation_outside_scope_at_constant_total'],'40')
        self.assertEqual(row['signed_headroom_base'],'-40')
        self.assertEqual(row['breached_limits'],['max_weight','max_value'])

    def test_absolute_limit_can_be_tighter_than_weight_limit(self):
        row=analyze(sample())['counterparty_exposures'][2]
        self.assertEqual(row['maximum_permitted_value_at_current_total'],'140')
        self.assertEqual(row['minimum_reallocation_outside_scope_at_constant_total'],'10')
        self.assertEqual(row['breached_limits'],['max_value'])

    def test_group_combines_related_counterparties(self):
        row=analyze(sample())['group_exposures'][0]
        self.assertEqual(row['gross_exposure_base'],'300');self.assertEqual(row['weight'],'2/3')
        self.assertEqual(row['minimum_reallocation_outside_scope_at_constant_total'],'30')

    def test_exact_absolute_limit_is_allowed(self):
        row=analyze(sample())['group_exposures'][1]
        self.assertEqual(row['gross_exposure_base'],'150');self.assertEqual(row['signed_headroom_base'],'0')
        self.assertFalse(row['breached']);self.assertEqual(row['breached_limits'],[])

    def test_only_weight_and_only_absolute_limits_supported(self):
        result=analyze(sample())
        self.assertIsNone(result['counterparty_exposures'][1]['max_value_base'])
        self.assertIsNone(result['group_exposures'][1]['max_weight'])

    def test_all_limits_clear_after_explicit_looser_configuration(self):
        data=sample()
        for family in ('counterparty_limits','group_limits'):
            for limits in data[family].values():limits.update(max_weight='1',max_value=None)
        self.assertTrue(analyze(data)['all_configured_limits_satisfied'])

    def test_zero_limit_reports_full_exposure(self):
        data=sample();data['counterparty_limits']['BANK_A']={'max_weight':'0','max_value':None}
        row=analyze(data)['counterparty_exposures'][0]
        self.assertEqual(row['minimum_reallocation_outside_scope_at_constant_total'],'220')

    def test_instrument_and_currency_totals_reconcile(self):
        result=analyze(sample())
        for key in ('instrument_exposures','currency_exposures','counterparty_exposures','group_exposures'):
            self.assertEqual(sum(Fraction(x['gross_exposure_base']) for x in result[key]),450)
            self.assertEqual(sum(Fraction(x['weight']) for x in result[key]),1)
        self.assertEqual({x['currency']:x['gross_exposure_base'] for x in result['currency_exposures']},{'EUR':'120','GBP':'150','USD':'180'})

    def test_independent_seeded_value_and_limit_oracles(self):
        rng=random.Random(15001)
        for _ in range(40):
            data=sample();values=[rng.randrange(1,10000) for __ in data['exposures']]
            for exposure,value in zip(data['exposures'],values):exposure['amount']=str(value)
            independent=[Fraction(x['amount'])*Fraction(data['fx_rates'][x['currency']]) for x in data['exposures']]
            total=sum(independent);result=analyze(data)
            self.assertEqual(Fraction(result['gross_exposure_base']),total)
            expected=independent[0]+independent[1]
            permitted=min(total*Fraction(2,5),200)
            self.assertEqual(Fraction(result['counterparty_exposures'][0]['minimum_reallocation_outside_scope_at_constant_total']),max(0,expected-permitted))

    def test_input_immutable_and_exposure_order_irrelevant(self):
        data=sample();saved=deepcopy(data);expected=analyze(data)
        self.assertEqual(data,saved);data['exposures'].reverse();data['fx_rates']=dict(reversed(list(data['fx_rates'].items())))
        self.assertEqual(analyze(data),expected)

    def test_small_values_are_not_rounded_to_zero(self):
        data=sample();first(data)['amount']='0.00000001'
        row=analyze(data)['normalized_exposures'][1]
        self.assertEqual(row['exposure_id'],'A_USD');self.assertEqual(row['gross_exposure_base'],'1/100000000')

    def test_fx_age_exact_boundary(self):
        data=sample();data['max_fx_age_seconds']=60
        self.assertEqual(analyze(data)['fx_age_seconds'],60)
        data['max_fx_age_seconds']=59
        with self.assertRaises(TreasuryError):analyze(data)


class TreasuryRejectionTests(unittest.TestCase):
    def test_request_schema_and_field_shapes(self):
        for value in (None,[],{},True):
            with self.subTest(value=value),self.assertRaises(TreasuryError):analyze(value)
        data=sample();data['extra']=True
        with self.assertRaises(TreasuryError):analyze(data)
        for version in (1,True,'2.0',None):
            data=sample();data['schema_version']=version
            with self.assertRaises(TreasuryError):analyze(data)

    def test_duplicate_exposure_id_rejected_globally(self):
        data=sample();data['exposures'][1]['exposure_id']=first(data)['exposure_id']
        with self.assertRaises(TreasuryError):analyze(data)

    def test_contradictory_counterparty_group_rejected(self):
        data=sample();data['exposures'][1]['group_id']='DIFFERENT'
        with self.assertRaises(TreasuryError):analyze(data)

    def test_identifier_normalization_is_not_silent(self):
        for key in ('exposure_id','account_id','counterparty_id','group_id'):
            for bad in ('lower',' A','../X','A'*65,True,None):
                data=sample();first(data)[key]=bad
                with self.subTest(key=key,bad=bad),self.assertRaises(TreasuryError):analyze(data)

    def test_amounts_reject_netting_zero_float_bool_and_exponents(self):
        for bad in ('-100','0','-0','NaN','1e2','01','1.000000001','9'*19,1,1.5,True,None):
            data=sample();first(data)['amount']=bad
            with self.subTest(bad=bad),self.assertRaises(TreasuryError):analyze(data)

    def test_unknown_instrument_type_is_not_inferred(self):
        for bad in ('insured_deposit','bond',True,None,[]):
            data=sample();first(data)['instrument_type']=bad
            with self.assertRaises(TreasuryError):analyze(data)

    def test_missing_and_extra_exposure_fields_rejected(self):
        for key in ('amount','counterparty_id','instrument_type'):
            data=sample();del first(data)[key]
            with self.assertRaises(TreasuryError):analyze(data)
        data=sample();first(data)['insured']=True
        with self.assertRaises(TreasuryError):analyze(data)

    def test_every_counterparty_requires_explicit_limits(self):
        data=sample();del data['counterparty_limits']['BANK_B']
        with self.assertRaises(TreasuryError):analyze(data)

    def test_every_group_requires_explicit_limits(self):
        data=sample();del data['group_limits']['GROUP_C']
        with self.assertRaises(TreasuryError):analyze(data)

    def test_unused_limit_keys_are_not_silently_ignored(self):
        for family in ('counterparty_limits','group_limits'):
            data=sample();data[family]['UNKNOWN']={'max_weight':'1','max_value':None}
            with self.assertRaises(TreasuryError):analyze(data)

    def test_null_both_limits_is_not_unrestricted(self):
        data=sample();data['counterparty_limits']['BANK_A']={'max_weight':None,'max_value':None}
        with self.assertRaises(TreasuryError):analyze(data)

    def test_limit_shape_and_bad_values(self):
        for bad in ({},{'max_weight':'0.4'},True,[],{'max_weight':'0.5','max_value':None,'extra':1}):
            data=sample();data['counterparty_limits']['BANK_A']=bad
            with self.assertRaises(TreasuryError):analyze(data)
        for key,bad in (('max_weight','1.1'),('max_weight',True),('max_weight',0.5),('max_value','-1'),('max_value',0)):
            data=sample();data['counterparty_limits']['BANK_A'][key]=bad
            with self.assertRaises(TreasuryError):analyze(data)

    def test_missing_fx_rate_rejected(self):
        data=sample();del data['fx_rates']['EUR']
        with self.assertRaises(TreasuryError):analyze(data)

    def test_base_rate_must_be_explicit_one(self):
        for bad in ('0','2',1,None):
            data=sample();data['fx_rates']['USD']=bad
            with self.assertRaises(TreasuryError):analyze(data)
        data=sample();del data['fx_rates']['USD']
        with self.assertRaises(TreasuryError):analyze(data)

    def test_fx_rates_are_strictly_positive_decimal_strings(self):
        for bad in ('0','-1','1e2','NaN',1,1.2,True,None):
            data=sample();data['fx_rates']['EUR']=bad
            with self.assertRaises(TreasuryError):analyze(data)

    def test_currency_syntax_and_fx_count(self):
        for bad in ('usd','US','USDD','ÜSD',True):
            data=sample();first(data)['currency']=bad
            with self.assertRaises(TreasuryError):analyze(data)
        data=sample();data['fx_rates']={'A'+chr(65+i//26)+chr(65+i%26):'1' for i in range(101)}
        with self.assertRaises(TreasuryError):analyze(data)

    def test_invalid_future_and_stale_fx_timestamps(self):
        for bad in ('2026-12-10T12:00:01Z','2026-12-09T11:59:00Z','2026-02-30T00:00:00Z','2026-12-10T11:59:00+00:00',None):
            data=sample();data['fx_as_of']=bad
            with self.assertRaises(TreasuryError):analyze(data)

    def test_age_setting_is_bounded_integer(self):
        for bad in (True,1.0,'300',-1,604801,None):
            data=sample();data['max_fx_age_seconds']=bad
            with self.assertRaises(TreasuryError):analyze(data)

    def test_empty_wrong_type_and_oversized_exposure_list(self):
        for bad in ([],None,{},[first(sample())]*10001):
            data=sample();data['exposures']=bad
            with self.assertRaises(TreasuryError):analyze(data)

    def test_ten_thousand_exposures_at_boundary_reconcile(self):
        data=sample();template=deepcopy(first(data));data['exposures']=[dict(template,exposure_id='E'+str(i),amount='1') for i in range(10000)]
        data['counterparty_limits']={'BANK_A':{'max_weight':'1','max_value':None}};data['group_limits']={'GROUP_A':{'max_weight':'1','max_value':None}}
        result=analyze(data)
        self.assertEqual(result['exposure_count'],10000);self.assertEqual(result['gross_exposure_base'],'10000')
        self.assertTrue(result['all_configured_limits_satisfied'])

    def test_counterparty_quantity_is_bounded(self):
        data=sample();template=first(data);data['exposures']=[dict(template,exposure_id='E'+str(i),counterparty_id='B'+str(i)) for i in range(1001)]
        with self.assertRaises(TreasuryError):analyze(data)


class TreasuryCliTests(unittest.TestCase):
    def cli(self,raw):
        return subprocess.run([sys.executable,'-m','prl_treasury_concentration'],cwd=ROOT,input=raw,capture_output=True,timeout=20)

    def test_cli_exact_fixture_and_api(self):
        data=sample();proc=self.cli(json.dumps(data).encode())
        self.assertEqual(proc.returncode,0,proc.stderr);self.assertEqual(proc.stderr,b'')
        self.assertEqual(json.loads(proc.stdout),{'status':'OK','result':analyze(data)})
        self.assertEqual(json.loads(proc.stdout),json.loads((ROOT/'examples/treasury_limits_expected.json').read_text()))
        self.assertEqual(__version__,'0.1.0')

    def test_cli_rejects_duplicate_nonfinite_deep_and_bad_utf8(self):
        for raw in (b'{"x":1,"x":2}',b'{"x":NaN}',b'\xff',b'{',b'['*2000+b'0'+b']'*2000):
            proc=self.cli(raw);self.assertEqual(proc.returncode,2);self.assertEqual(proc.stderr,b'')
            self.assertEqual(json.loads(proc.stdout)['status'],'INVALID_INPUT')

    def test_four_megabyte_input_boundary(self):
        raw=json.dumps(sample()).encode();raw+=b' '*(checker.MAX_INPUT_BYTES-len(raw))
        self.assertEqual(self.cli(raw).returncode,0);self.assertEqual(self.cli(raw+b' ').returncode,2)

    def test_package_has_no_risk_component_import_dependency(self):
        source='\n'.join(p.read_text() for p in (ROOT/'prl_treasury_concentration').glob('*.py'))
        self.assertNotIn('prl_risk_component',source)
        self.assertIn('dependencies = []',(ROOT/'pyproject.toml').read_text())


if __name__=='__main__':unittest.main()
