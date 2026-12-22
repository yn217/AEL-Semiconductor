import assert from 'node:assert/strict';
import { matrixRows, crossingsOfCell, linkTargets, sameCycleScope } from '../viewer/features/contracts/clock-reset-domain.mjs';

const m = { cells: [{ source: 'A', dest: 'B', relation: 'asynchronous', crossingIds: ['CX1'], findingCodes: [] }],
  crossings: [{ id: 'CX1', sourceClock: 'A', destClock: 'B', links: { circuit: 'RTL-1', sdc: null, source: 'SRC-1', evidence: '' } }] };
assert.equal(matrixRows(m)[0].key, 'A->B');
assert.deepEqual(matrixRows(null), []);
assert.equal(crossingsOfCell(m, 'A->B').length, 1);
assert.equal(crossingsOfCell(m, 'B->A').length, 0);
assert.deepEqual(linkTargets(m.crossings[0]).map((t) => t.ref), ['RTL-1', null, 'SRC-1', null]);
assert.equal(linkTargets(undefined).length, 4);
assert.equal(sameCycleScope({ clock: 'A' }, { clock: 'B' }), false);
assert.equal(sameCycleScope({ clock: 'A' }, { clock: 'A' }), true);
assert.equal(sameCycleScope({}, {}), false);
console.log('ok');
