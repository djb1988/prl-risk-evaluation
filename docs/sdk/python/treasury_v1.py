"""Run independently installed treasury, including configured coverage checks."""
from copy import deepcopy
import json
from pathlib import Path
from prl_treasury_concentration import analyze, TreasuryError

FIXTURES = Path(__file__).resolve().parents[1] / 'fixtures'
request = json.loads((FIXTURES / 'treasury_limits.json').read_text())
expected = json.loads((FIXTURES / 'treasury_limits_expected.json').read_text())
actual = {'status': 'OK', 'result': analyze(request)}
assert actual == expected
result = actual['result']
assert result['gross_exposure_base'] == '450'
by_counterparty = {row['counterparty_id']: row for row in result['counterparty_exposures']}
assert by_counterparty['BANK_A']['minimum_reallocation_outside_scope_at_constant_total'] == '40'
# Every observed group needs explicit configured coverage.
bad = deepcopy(request)
del bad['group_limits']['GROUP_A']
try:
    analyze(bad)
except TreasuryError:
    pass
else:
    raise AssertionError('Missing group limit was accepted')
print(json.dumps({'status': 'PASS', 'example': 'python-treasury-v1',
                  'gross_exposure_base': result['gross_exposure_base'],
                  'bank_a_independent_excess': '40', 'missing_limit_rejected': True}, sort_keys=True))
