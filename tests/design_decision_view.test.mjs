import assert from 'node:assert/strict';
import { decisionRows, renderDecisionRecords } from '../viewer/features/contracts/design-decision.mjs';

class El { constructor(t) { this.tag = t; this.children = []; this.textContent = ''; this.attrs = {}; }
  append(...c) { this.children.push(...c); } setAttribute(k, v) { this.attrs[k] = v; } }
const doc = { createElement: (t) => new El(t) };
const walk = (e, f) => { f(e); e.children.forEach((c) => walk(c, f)); };
const find = (e, pred) => { const a = []; walk(e, (x) => pred(x) && a.push(x)); return a; };

const base = { id: 'DD-1', title: 'Full write policy', decision: 'Reject write', rationale: 'data must not be lost',
  rationaleConfirmed: true, sourceAnchorRefs: ['ANC-1'], unresolvedRequirementRefs: [] };
const result = { rows: [{ ...base, revision: 2, version: 'current' }, { ...base, revision: 1, version: 'superseded', decision: 'Overwrite' }], diagnostics: [] };

const root = renderDecisionRecords(doc, result);
const cards = find(root, (x) => x.tag === 'article');
assert.deepEqual(cards.map((c) => c.attrs['data-version']), ['current', 'superseded']);
assert.ok(cards[0].children[0].textContent.includes('現行'));
assert.ok(cards[1].children[0].textContent.includes('旧版'));
const field = (c, n) => find(c, (x) => x.attrs['data-field'] === n)[0].textContent;
assert.equal(field(cards[1], 'decision'), 'Overwrite');
assert.equal(field(cards[0], 'rationale'), 'data must not be lost');
assert.equal(field(cards[0], 'sourceAnchorRefs'), 'ANC-1');
for (const bad of ['input', 'textarea', 'form', 'button', 'a']) assert.equal(find(root, (x) => x.tag === bad).length, 0, bad);

// abnormal: unknown rationale, missing fields, diagnostics, empty
const odd = renderDecisionRecords(doc, { rows: [{ id: 'DD-2', revision: 1, version: 'weird', rationale: 'unknown', rationaleConfirmed: false, unresolvedRequirementRefs: ['REQ-9'] }, null],
  diagnostics: [{ id: 'DD-3', errors: ['duplicate revision'] }] });
const oc = find(odd, (x) => x.tag === 'article')[0];
assert.equal(oc.attrs['data-version'], 'unknown');
assert.ok(field(oc, 'rationale').includes('未確認'));
assert.equal(field(oc, 'sourceAnchorRefs'), '原文参照なし');
assert.equal(field(oc, 'decision'), 'undecided');
const all = []; walk(odd, (x) => x.textContent && all.push(x.textContent));
assert.ok(all.some((s) => s.includes('REQ-9')) && all.some((s) => s.includes('duplicate revision')));
assert.ok(!all.some((s) => /承認済|PASS/.test(s)));
assert.equal(decisionRows(undefined).length, 0);
assert.ok(find(renderDecisionRecords(doc, {}), (x) => x.textContent.includes('設計判断はありません')).length === 1);

const scoped = renderDecisionRecords(doc, { rows: [{ ...base, revision: 2, version: 'current', profileId: 'RTL', componentRef: 'SYNC_FIFO', instancePath: 'u_fifo', approval: 'not_evaluated', rejected: [{ id: 'OVER', reason: 'loses data' }] }], diagnostics: [] });
const sc = find(scoped, (x) => x.tag === 'article')[0];
assert.equal(field(sc, 'scope'), '適用 scope · RTL / SYNC_FIFO / u_fifo');
assert.equal(field(sc, 'approval'), '承認状態 · 未評価（候補・未採用）');
assert.ok(find(sc, (x) => x.textContent === '却下案 · OVER · loses data').length === 1);
const forged = renderDecisionRecords(doc, { rows: [{ ...base, revision: 1, version: 'current', approval: 'approved' }], diagnostics: [] });
assert.ok(!JSON.stringify(forged.children).includes('承認済'));
assert.equal(field(find(forged, (x) => x.tag === 'article')[0], 'approval'), '承認状態 · 未評価');
console.log('design decision view: PASS');
