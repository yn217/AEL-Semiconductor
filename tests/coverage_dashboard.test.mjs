import assert from 'node:assert/strict'
import {cellText} from '../viewer/features/coverage/coverage-dashboard.mjs'

assert.deepEqual(cellText({state: 'unknown', reason: '分母不明'}), {text: '—', title: '分母不明'})
assert.equal(cellText({state: 'incomplete', numerator: 1, denominator: 3, percent: 33.33}).text, '1/3 未達')
assert.equal(cellText({state: 'complete', numerator: 2, denominator: 2, percent: 100}).text, '2/2 充足')
assert.equal(cellText({state: 'count', count: 0}).text, '0')
console.log('PASS: coverage dashboard cell rendering')
