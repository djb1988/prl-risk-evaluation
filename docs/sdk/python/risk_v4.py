"""Run the schema4.0 Python API against an installed distribution."""
from copy import deepcopy
import json
from pathlib import Path
from prl_risk_component import analyze_v4
from prl_risk_component.contract import ContractError

FIXTURES = Path(__file__).resolve().parents[1] / 'fixtures'
request = json.loads((FIXTURES / 'v4_multicurrency.json').read_text())
expected = json.loads((FIXTURES / 'v4_multicurrency_expected.json').read_text())
actual = {'status': 'OK', 'result': analyze_v4(request)}
assert actual == expected
household = actual['result']['household']
assert household['total_market_value_base'] == '323'
assert household['concentration']['hhi'] == '50489/104329'
# Rates are caller supplied. A missing quote must stop the calculation.
bad = deepcopy(request)
del bad['fx_rates']['EUR']
try:
    analyze_v4(bad)
except ContractError:
    pass
else:
    raise AssertionError('Missing FX rate was accepted')
print(json.dumps({'status': 'PASS', 'example': 'python-risk-v4',
                  'total_market_value_base': household['total_market_value_base'],
                  'exact_hhi': household['concentration']['hhi'],
                  'missing_rate_rejected': True}, sort_keys=True))
