"""Portfolio Risk Labs | Reproducible offline evaluation using synthetic data only.

Place this file and the three named public wheels in one directory.
Run python -I acceptance_demo.py. No installation or external calls are needed.
"""
import hashlib
import json
from pathlib import Path
import sys

WHEELS = {
    'prl_risk_component-0.4.0-py3-none-any.whl': 'ed73bdd629413814f6bb6c967691487bb55a2e27dcf14fd6a20655610a49332c',
    'prl_treasury_concentration-0.1.0-py3-none-any.whl': 'bda13f61fba65235b323c4ee6bcdee906c0586d8e1b8f8d1ebddffb54ebd8ce4',
    'prl_fiduciary_evidence-0.2.0-py3-none-any.whl': '5b6e425579ba3755b31c08d3cd640ec513b34047d5206401557595ed5ed0b7d8',
}


def require(ok, label):
    if not ok:
        raise ValueError(label)


def run():
    for name, expected in WHEELS.items():
        path = Path(__file__).resolve().with_name(name)
        require(path.is_file() and not path.is_symlink() and path.stat().st_size < 100000
                and hashlib.sha256(path.read_bytes()).hexdigest() == expected, 'Check download of ' + name)
        sys.path.insert(0, str(path))
    from prl_risk_component.v3 import analyze_v3
    from prl_treasury_concentration import analyze
    from prl_fiduciary_evidence import generate_suitability_receipt, verify_suitability_receipt

    # Two securities at $100 each. At 40% of $200 each must fall to $80.
    request = dict(schema_version='3.0', max_non_cash_weight='0.4', accounts=[
        dict(account_id='A'+i, category='taxable', lots=[
            dict(lot_id='L'+i, ticker='EQ'+i, asset_class='equity', shares='10',
                 price='10', cost_basis_per_share='8', holding_period='long_term')]) for i in ('1','2')])
    result = analyze_v3(request)
    plan = result['remediation']
    proceeds = {row['account_id']:row['sale_proceeds'] for row in plan['cash_by_account']}
    require(plan['minimum_sale_notional']=='40' and plan['cap_satisfied'] and plan['exact_value_conservation']
            and proceeds=={'A1':'20','A2':'20'},'Equity sleeve expectation failed')

    def book(cash):
        # The bank book is separate from the equity sleeve. Keep proceeds in each source account.
        positions = [('OLD1','A1','BANK_A','100'),('OLD2','A2','BANK_B','100')]
        positions += [('NEW'+a,a,'BANK_A',v) for a,v in cash.items()]
        def limit(value):
            return dict(max_weight=value, max_value=None)
        return analyze(dict(schema_version='1.0',as_of='2026-12-12T12:00:00Z',base_currency='USD',
                            fx_as_of='2026-12-12T12:00:00Z',max_fx_age_seconds=0,fx_rates={'USD':'1'},
                            exposures=[dict(exposure_id=i, account_id=a, counterparty_id=b, group_id='G'+b,
                                            currency='USD',amount=v,instrument_type='deposit') for i,a,b,v in positions],
                            counterparty_limits={'BANK_A':limit('0.55'),'BANK_B':limit('0.8')},
                            group_limits={'GBANK_A':limit('0.8'),'GBANK_B':limit('0.8')}))

    before, after = book({}), book(proceeds)
    breaks = [r for r in after['counterparty_exposures'] if r['breached']]
    require(before['all_configured_limits_satisfied'] and after['gross_exposure_base']=='240'
            and [(r['counterparty_id'],r['weight']) for r in breaks]==[('BANK_A','7/12')]
            and all(not r['breached'] for r in after['group_exposures']), 'Bank limit expectation failed')

    policy = dict(policy_id='DEMO',policy_version='1',scope='Synthetic fixture',
                  thresholds={'max_non_cash_weight':'0.4'})
    record = dict(schema_version='1.0', actor_id='DEMO', record_id='RUN1', issued_at='2026-12-12T12:00:00Z',
                  policy_json=json.dumps(policy), risk_request_json=json.dumps(request),
                  risk_response_json=json.dumps(dict(status='OK',result=result)))
    original = generate_suitability_receipt(record)
    anchor = original['sha256']
    changed = generate_suitability_receipt(dict(record,policy_json=record['policy_json']+' '))
    def check(receipt, **options):
        return verify_suitability_receipt(json.dumps(receipt),**options)['valid']
    require(check(original,expected_sha256=anchor) and check(changed)
            and not check(changed,expected_sha256=anchor), 'Original anchor check failed')
    return dict(status='PASS',synthetic_only=True,simulated_sale_usd='40',bank_a_weight_before='1/2',
                bank_a_weight_after='7/12',bank_a_limit='11/20',breached_counterparty='BANK_A',
                original_receipt_sha256=anchor,changed_receipt_self_consistent=True,
                changed_receipt_rejected_by_original_anchor=True,
                scope='Simulation and byte integrity only. No transaction, identity or business truth is verified.')


if __name__ == '__main__':
    print(json.dumps(run(),indent=2))
