import assert from 'node:assert/strict';
import { validityRows, renderValidityEvaluations } from '../viewer/features/contracts/signal-validity.mjs';

class El { constructor(t) { this.tag = t; this.children = []; this.textContent = ''; this.attrs = {}; }
  append(...c) { this.children.push(...c); } setAttribute(k, v) { this.attrs[k] = v; } }
const doc = { createElement: (t) => new El(t) };
const walk = (e, f) => { f(e); e.children.forEach((c) => walk(c, f)); };
const find = (e, pred) => { const a = []; walk(e, (x) => pred(x) && a.push(x)); return a; };
const field = (c, n) => find(c, (x) => x.attrs['data-field'] === n)[0];

const row = { contractRef: 'SV-1@1', obligationRef: 'value', obligationKind: 'value', expected: '10100101', observed: '10100100', validity: 'invalid', observation: 'known',
  comparedBitRanges: [[7, 4]], status: 'not_applicable', reason: 'guard false',
  validLines: [{ path: 'examples/sync_fifo/rtl/sync_fifo.sv', line: 48 }] };
const jumps = [];
const root = renderValidityEvaluations(doc, { rows: [row] }, (p, l) => jumps.push([p, l]));
const card = find(root, (x) => x.tag === 'article')[0];
assert.equal(card.attrs['data-status'], 'not_applicable');
assert.ok(field(card, 'validCondition').children[0].textContent.includes('無効'));
assert.ok(field(card, 'dataObservation').children[0].textContent.includes('既知値'));
assert.ok(field(card, 'dataObservation').children[1].textContent.includes('[7:4]'));
const btn = find(card, (x) => x.tag === 'button')[0];
assert.equal(btn.attrs['data-jump-line'], '48');
assert.ok(field(card, 'obligation').children[2].textContent.includes('[7:4]'));
assert.ok(field(card, 'obligation').children[3].textContent.includes('value'));
assert.ok(field(card, 'obligation').children[0].textContent.includes('10100101'));
assert.ok(field(card, 'obligation').children[1].textContent.includes('10100100'));
btn.onclick();
assert.deepEqual(jumps, [['examples/sync_fifo/rtl/sync_fifo.sv', 48]]);

// abnormal: missing observation is unobserved (not 0), unknown validity, no RTL line, bad rows/values
const odd = renderValidityEvaluations(doc, { rows: [{ obligationRef: 'o', validity: 'bogus', observation: 'missing', status: 'weird', validLines: [{ path: 1, line: 'x' }] }, null] });
const oc = find(odd, (x) => x.tag === 'article');
assert.equal(oc.length, 1);
assert.equal(oc[0].attrs['data-status'], 'unknown');
assert.ok(field(oc[0], 'dataObservation').children[0].textContent.includes('未観測'));
assert.ok(!/[:：]\s*0\b/.test(field(oc[0], 'dataObservation').children[0].textContent));
assert.ok(field(oc[0], 'validCondition').children[0].textContent.includes('不明'));
assert.equal(find(oc[0], (x) => x.tag === 'button').length, 0);
assert.ok(find(oc[0], (x) => x.textContent === 'RTL行未特定').length === 1);
const noop = find(renderValidityEvaluations(doc, { rows: [row] }), (x) => x.tag === 'button')[0];
assert.doesNotThrow(() => noop.onclick());
assert.equal(validityRows(undefined).length, 0);
assert.ok(find(renderValidityEvaluations(doc, {}), (x) => x.textContent.includes('評価結果はありません')).length === 1);
for (const bad of ['input', 'textarea', 'form', 'a']) assert.equal(find(root, (x) => x.tag === bad).length, 0, bad);
console.log('signal validity view: PASS');
