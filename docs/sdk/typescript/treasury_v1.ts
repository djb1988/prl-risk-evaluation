/** Node24 native TypeScript execution. Type stripping is not static typechecking. */
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {readFileSync} from 'node:fs';

type ExactRational = string;
type Exposure = {
  counterparty_id: string;
  gross_exposure_base: ExactRational;
  minimum_reallocation_outside_scope_at_constant_total: ExactRational;
};
type TreasuryEnvelope = {
  status: 'OK';
  result: {
    schema_version: '1.0';
    component_version: '0.1.0';
    gross_exposure_base: ExactRational;
    counterparty_exposures: Exposure[];
  };
};

function isObject(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}
function checkedEnvelope(value: unknown): TreasuryEnvelope {
  if (!isObject(value) || value.status !== 'OK' || !isObject(value.result)) throw new Error('Invalid envelope');
  const result = value.result;
  if (result.schema_version !== '1.0' || result.component_version !== '0.1.0' ||
      typeof result.gross_exposure_base !== 'string' || !Array.isArray(result.counterparty_exposures)) {
    throw new Error('Unsupported treasury result');
  }
  for (const row of result.counterparty_exposures) {
    if (!isObject(row) || typeof row.counterparty_id !== 'string' ||
        typeof row.gross_exposure_base !== 'string' ||
        typeof row.minimum_reallocation_outside_scope_at_constant_total !== 'string') {
      throw new Error('Invalid counterparty result');
    }
  }
  // This example checks its consumed fields and then compares the entire golden
  // fixture. An application accepting arbitrary results should validate the full schema.
  return value as TreasuryEnvelope;
}

const python = process.env.PRL_PYTHON;
if (!python) throw new Error('Set PRL_PYTHON to the installed-wheel virtualenv Python');
const input = readFileSync(new URL('../fixtures/treasury_limits.json', import.meta.url));
if (input.byteLength > 4 * 1024 * 1024) throw new Error('Input exceeds 4MiB');
const completed = spawnSync(python, ['-I', '-m', 'prl_treasury_concentration'], {
  input, encoding: 'utf8', timeout: 5000, maxBuffer: 8 * 1024 * 1024,
  windowsHide: true, shell: false, stdio: ['pipe', 'pipe', 'pipe'],
});
if (completed.error || completed.status !== 0 || completed.stderr !== '') {
  throw new Error('Local treasury calculation did not complete cleanly');
}
const result = checkedEnvelope(JSON.parse(completed.stdout));
const expected: unknown = JSON.parse(readFileSync(new URL('../fixtures/treasury_limits_expected.json', import.meta.url), 'utf8'));
assert.deepStrictEqual(result, expected);
const bank = result.result.counterparty_exposures.find(row => row.counterparty_id === 'BANK_A');
assert.equal(bank?.minimum_reallocation_outside_scope_at_constant_total, '40');
console.log(JSON.stringify({status: 'PASS', example: 'typescript-treasury-v1',
  gross_exposure_base: result.result.gross_exposure_base,
  bank_a_independent_excess: bank?.minimum_reallocation_outside_scope_at_constant_total}));
