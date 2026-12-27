import assert from 'node:assert/strict';
import { matrixRows, crossingsOfCell, linkTargets, sameCycleScope } from '../viewer/features/contracts/clock-reset-domain.mjs';

const m = { cells: [{ source: 'A', dest: 'B', relation: 'asynchronous', crossingIds: ['CX1'], findingCodes: [] }],
  crossings: [{ id: 'CX1', sourceClock: 'A', destClock: 'B', links: { circuit: 'RTL-1', declaration: null, source: 'SRC-1', evidence: '' } }] };
assert.equal(matrixRows(m)[0].key, 'A->B');
assert.deepEqual(matrixRows(null), []);
assert.equal(crossingsOfCell(m, 'A->B').length, 1);
assert.equal(crossingsOfCell(m, 'B->A').length, 0);
assert.deepEqual(linkTargets(m.crossings[0]).map((t) => t.ref), ['RTL-1', null, 'SRC-1', null]);
assert.equal(linkTargets(undefined).length, 4);
assert.equal(sameCycleScope({ clock: 'A' }, { clock: 'B' }), false);
assert.equal(sameCycleScope({ clock: 'A' }, { clock: 'A' }), false);
assert.equal(sameCycleScope({ clock: 'A', domain: 'D1' }, { clock: 'A', domain: 'D1' }), true);
assert.equal(sameCycleScope({ clock: 'A', domain: 'D1' }, { clock: 'A', domain: 'D2' }), false);
assert.equal(sameCycleScope({}, {}), false);
import { renderClockResetDomain, acceptClockResetResponse } from '../viewer/features/contracts/clock-reset-domain.mjs';
class El {
  constructor(tag) { this.tag = tag; this.dataset = {}; this.children = []; this.textContent = ''; }
  append(...c) { this.children.push(...c); }
  replaceChildren() { this.children = []; }
  all(pred, out = []) { for (const c of this.children) { if (pred(c)) out.push(c); c.all(pred, out); } return out; }
}
const doc = { createElement: (t) => new El(t) };
const view = { snapshotId: 's1', profileId: 'p', status: 'ok', reason: null, clocks: ['A', 'B', 'C'],
  cells: [{ source: 'A', dest: 'B', relation: 'unknown', crossingIds: ['CX1'], findingCodes: ['relation-unknown'] }],
  crossings: [{ id: 'CX1', sourceClock: 'A', destClock: 'B', transferKind: 'unknown', syncMethod: '2ff', stages: 'unknown', relation: 'unknown',
    links: { circuit: 'top/u1', declaration: null, source: 'ANC-1', evidence: null } }],
  unassigned: [{ id: 'CX2', sourceClock: null, destClock: null, transferKind: 'unknown', syncMethod: 'unknown', stages: 'unknown', relation: 'unknown',
    links: { circuit: 'top', declaration: null, source: null, evidence: null } }],
  findings: [{ code: 'rejected', id: 'X', detail: 'bad' }] };
const host = new El('div');
const jumps = [];
const selected = [];
renderClockResetDomain(doc, host, view, { current: 's1', select: (k) => selected.push(k), jump: (...a) => jumps.push(a) });
const byRow = (r) => host.all((n) => n.dataset.row === r);
const cell = byRow('cell')[0];
assert.match(cell.textContent, /未判定/);
assert.doesNotMatch(cell.textContent, /: unknown/);
assert.equal(cell.dataset.relation, 'unknown');
assert.equal(byRow('crossing').length, 1);
cell.children[0].onclick();
assert.deepEqual(selected, ['A->B']);
assert.equal(host.dataset.selected, 'A->B');
const crossings = byRow('crossing');
assert.equal(crossings.length, 2);
const open = crossings.find((c) => c.dataset.id === 'CX1');
assert.equal(open.dataset.sharedCycle, 'false');
assert.match(open.textContent, /送信cycle\(A\).*受信cycle\(B\)/);
assert.doesNotMatch(open.textContent, /unknown/);
const links = open.all((n) => n.dataset.link);
assert.deepEqual(links.map((b) => [b.dataset.link, b.disabled]), [['circuit', false], ['declaration', true], ['source', false], ['evidence', true]]);
assert.match(links[1].textContent, /未リンク/);
links[1].onclick();
assert.equal(jumps.length, 0);
links[2].onclick();
assert.deepEqual(jumps, [['source', 'ANC-1', 'CX1']]);
const lost = crossings.find((c) => c.dataset.id === 'CX2');
assert.match(lost.textContent, /送信cycle\(未判定\)/);
assert.equal(lost.dataset.sharedCycle, 'false');
assert.equal(host.all((n) => n.dataset.finding).length, 1);
const stale = new El('div');
renderClockResetDomain(doc, stale, view, { current: 's2' });
assert.equal(stale.all((n) => n.dataset.select)[0].disabled, true);
assert.equal(stale.all((n) => n.dataset.link).every(n=>n.disabled),true);
assert.equal(acceptClockResetResponse(view, 's1').ok, true);
assert.equal(acceptClockResetResponse(view, 's2').reason, 'snapshot-mismatch');
assert.equal(acceptClockResetResponse(view, 's1', 'other').reason, 'profile-mismatch');
assert.equal(acceptClockResetResponse({}, 's1').reason, 'invalid');
renderClockResetDomain(doc, host, null, { current: 's1' });
assert.equal(byRow('cell').length, 0);
console.log('ok');
