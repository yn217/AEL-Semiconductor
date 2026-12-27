// Isolated viewer interaction checks. No browser or external data is required.
import assert from 'node:assert/strict';
import { renderClockResetDomain, sameCycleScope } from '../viewer/features/contracts/clock-reset-domain.mjs';

class Element {
  constructor() { this.dataset = {}; this.children = []; this.textContent = ''; }
  append(...children) { this.children.push(...children); }
  replaceChildren() { this.children = []; }
  find(predicate) {
    return this.children.flatMap(child => [...(predicate(child) ? [child] : []), ...child.find(predicate)]);
  }
}
const doc = { createElement: () => new Element() };
const view = {
  snapshotId: 'S1', status: 'ok',
  cells: [{ source: 'A', dest: 'B', relation: 'async', crossingIds: ['C1'] }],
  crossings: [{ id: 'C1', sourceClock: 'A', destClock: 'B', sourceDomain: 'DA', destDomain: 'DB',
    links: { circuit: 'rtl/u1', source: 'anchor-1', declaration: null, evidence: null } }]
};
const host = new Element(), selected = [], jumps = [];
renderClockResetDomain(doc, host, view, {
  current: 'S1', select: key => selected.push(key), jump: (...args) => jumps.push(args)
});
const select = host.find(e => e.dataset.select === 'A->B')[0];
select.onclick();
assert.deepEqual(selected, ['A->B']);
const row = host.find(e => e.dataset.id === 'C1')[0];
assert.equal(row.dataset.sharedCycle, 'false');
assert.match(row.textContent, /送信cycle\(A\).*受信cycle\(B\)/);
for (const kind of ['source', 'circuit']) {
  const button = row.find(e => e.dataset.link === kind)[0];
  assert.equal(button.disabled, false);
  button.onclick();
}
assert.deepEqual(jumps, [['source', 'anchor-1', 'C1'], ['circuit', 'rtl/u1', 'C1']]);
select.onclick();
assert.deepEqual(selected, ['A->B', 'A->B']);
assert.equal(sameCycleScope({ clock: 'A', domain: 'DA' }, { clock: 'B', domain: 'DB' }), false);
assert.equal(sameCycleScope({ clock: 'A', domain: 'DA' }, { clock: 'A', domain: 'DA' }), true);
const stale = new Element();
renderClockResetDomain(doc, stale, view, { current: 'S2' });
assert.equal(stale.find(e => e.dataset.select === 'A->B')[0].disabled, true);
