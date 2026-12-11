/** Node subprocess integration; exact monetary values remain JSON strings. */
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {localPython} from './local_python.mjs';

const input = await readFile(new URL('../fixtures/v4_multicurrency.json', import.meta.url), 'utf8');
const expected = JSON.parse(await readFile(new URL('../fixtures/v4_multicurrency_expected.json', import.meta.url), 'utf8'));
const actual = JSON.parse(await localPython('prl_risk_component.v4', input));
assert.deepStrictEqual(actual, expected);
const row = actual.result.household.sector_exposures.find(value => value.sector === 'TECH');
assert.equal(row.excess_value_at_constant_total, '93/2');
// Keep '93/2' exact. A display-only decimal conversion would need an explicit
// rounding policy and must not feed back into this calculation.
console.log(JSON.stringify({status: 'PASS', example: 'node-risk-v4',
  total_market_value_base: actual.result.household.total_market_value_base,
  independent_tech_excess: row.excess_value_at_constant_total}));
