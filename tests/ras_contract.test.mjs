import assert from 'node:assert/strict'
import {rasRowsModel, renderRasComparison, acceptRasResponse} from '../viewer/features/contracts/ras-contract.mjs'

class El {
  constructor(tag) { this.tag = tag; this.dataset = {}; this.children = []; this.textContent = '' }
  append(...c) { this.children.push(...c) }
  replaceChildren() { this.children = [] }
  all(pred, out = []) { for (const c of this.children) { if (pred(c)) out.push(c); c.all(pred, out) } return out }
}
const doc = {createElement: t => new El(t)}
const row = (aspect, expected, observed, status) => ({aspect, expected, observed, status})
const result = {
  controls: [{run: 'control', targetRef: 'P1', stale: false, findings: [], rows: [row('injectedBits', [], [], 'match')]}],
  injections: [
    {run: 'injection', targetRef: 'P1', stale: false, findings: [], rows: [
      row('injectedBits', [1], [1], 'match'), row('correctedValue', 5, 6, 'mismatch'), row('syndromeClass', undefined, 'S1', 'unknown')]},
    {run: 'injection', targetRef: 'P1', stale: true, findings: [{code: 'OUT_OF_GUARANTEE'}], rows: [row('notification', 'irq', 'irq', 'unknown')]},
  ],
}

// control and injection are separate sections
const host = new El('div')
renderRasComparison(doc, host, result)
const sections = host.children.map(s => s.dataset.rasSection)
assert.deepEqual(sections, ['control', 'injection'])
assert.equal(host.children[0].children.length, 1)
assert.equal(host.children[1].children.length, 2)

// match / mismatch / unknown are distinguished; unknown never reads as a value or a match
const rows = host.all(e => e.tag === 'tr')
const byAspect = a => rows.filter(r => r.dataset.aspect === a)
assert.equal(byAspect('correctedValue')[0].dataset.status, 'mismatch')
const unknownRow = byAspect('syndromeClass')[0]
assert.equal(unknownRow.dataset.status, 'unknown')
assert.match(unknownRow.textContent, /未判定 \/ "S1" unknown$/)
assert.doesNotMatch(unknownRow.textContent, /一致/)

// a stale run and its finding are marked; a core "unknown" is never promoted to match even if values are equal
const tables = host.all(e => e.tag === 'table')
assert.equal(tables.filter(t => t.dataset.stale === 'true').length, 1)
assert.equal(host.all(e => e.tag === 'caption')[0].dataset.findings, 'OUT_OF_GUARANTEE')
assert.equal(byAspect('notification')[0].dataset.status, 'unknown')

const axesHost = new El('div')
renderRasComparison(doc, axesHost, {injections: [{run: 'injection', targetRef: 'P1', applicability: 'applicable',
  execution: 'notRecorded', expectedClass: 'corrected', rows: [], findings: []}]})
const axesTable = axesHost.all(e => e.tag === 'table')[0]
assert.equal(axesTable.dataset.applicability, 'applicable')
assert.equal(axesTable.dataset.execution, 'notRecorded')

// a finding shows its evidence (anchor and span) instead of only the code
const evidenceHost = new El('div')
renderRasComparison(doc, evidenceHost, {controls: [], injections: [{run: 'injection', targetRef: 'P1', stale: false, rows: [],
  findings: [{code: 'TARGET_NOT_PROTECTED', id: 'FI-9', anchorRef: 'ANC-7', span: {start: 3, end: 9}}]}]})
const evidenceCaption = evidenceHost.all(e => e.tag === 'caption')[0]
assert.equal(evidenceCaption.textContent, 'TARGET_NOT_PROTECTED 原文 ANC-7 位置 {"start":3,"end":9}')
assert.equal(evidenceCaption.dataset.findings, 'TARGET_NOT_PROTECTED')

// abnormal: empty and undefined sections, unknown label for unexpected status
renderRasComparison(doc, host, {})
assert.equal(host.children.length, 2)
assert.equal(rasRowsModel({injections: [{run: 'injection', findings: [], rows: [row('log', null, null, 'weird')]}]}).injections[0].rows[0].label, 'unknown')

// version mismatch / invalid payload rejected
assert.equal(acceptRasResponse({snapshotId: 'a'}, 'a').ok, true)
assert.equal(acceptRasResponse({snapshotId: 'b'}, 'a').reason, 'snapshot-mismatch')
assert.equal(acceptRasResponse(null, 'a').ok, false)

// selecting a row syncs its id and source position; switching clears the previous selection
const selectHost = new El('div')
const selected = []
renderRasComparison(doc, selectHost, {controls: [], injections: [
  {id: 'FI-1', run: 'injection', targetRef: 'P1', stale: false, anchorRef: 'ANC-1', span: {start: 1, end: 2}, findings: [], rows: []},
  {id: 'FI-2', run: 'injection', targetRef: 'P1', stale: false, findings: [], rows: []}]},
  () => {}, sel => selected.push(sel))
const selectTables = selectHost.all(e => e.tag === 'table')
selectTables[0].children[0].children[0].onclick()
assert.deepEqual(selected.at(-1), {id: 'FI-1', run: 'injection', targetRef: 'P1', stale: false, anchorRef: 'ANC-1', span: {start: 1, end: 2}})
assert.equal(selectTables[0].dataset.selected, 'true')
selectTables[1].children[0].children[0].onclick()
assert.equal(selectTables[0].dataset.selected, '')
assert.equal(selected.at(-1).id, 'FI-2')
assert.equal(selected.at(-1).anchorRef, null)

// Current source links navigate, while stale source links cannot navigate.
const jumps = [], sourceHost = new El('div')
renderRasComparison(doc, sourceHost, {injections: [
  {id: 'FI-1', run: 'injection', anchorRef: 'ANC-1', rows: [], findings: []},
  {id: 'FI-2', run: 'injection', anchorRef: 'ANC-2', stale: true, rows: [], findings: []}
]}, id => jumps.push(id))
const sourceButtons = sourceHost.all(e => e.tag === 'button')
assert.equal(sourceButtons[1].disabled, true)
sourceButtons[0].onclick()
sourceButtons[1].onclick()
assert.deepEqual(jumps, ['ANC-1'])

// a stale row never hands out its source position as current evidence
const staleHost = new El('div')
const staleSelected = []
renderRasComparison(doc, staleHost, {controls: [], injections: [
  {id: 'FI-3', run: 'injection', targetRef: 'P1', stale: true, anchorRef: 'ANC-3', span: {start: 0, end: 1}, findings: [], rows: []}]},
  () => {}, sel => staleSelected.push(sel))
staleHost.all(e => e.tag === 'table')[0].children[0].children[0].onclick()
assert.deepEqual(staleSelected[0], {id: 'FI-3', run: 'injection', targetRef: 'P1', stale: true, anchorRef: null, span: null})
console.log('ras contract gui ok')
