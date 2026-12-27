import assert from 'node:assert/strict'
import { renderCoherency, acceptCoherencyResponse } from '../viewer/features/contracts/coherency-contract.mjs'

class El {
  constructor(tag) { this.tag = tag; this.dataset = {}; this.children = []; this.textContent = '' }
  append(...c) { this.children.push(...c) }
  replaceChildren() { this.children = [] }
  all(pred, out = []) { for (const c of this.children) { if (pred(c)) out.push(c); c.all(pred, out) } return out }
}
const doc = { createElement: t => new El(t) }
const view = { snapshotId: 's1', profileId: 'p', status: 'ok', reason: null,
  lines: [{ lineRef: 'L0', rows: [
    { recordId: 'a', agentRef: 'A0', status: 'observed', state: 'M', owner: 'A0', sharers: [], dirty: false, transientRefs: 'unknown', sourceAnchorRefs: ['ANC-S'] },
    { recordId: 'b', agentRef: 'A1', status: 'observed', state: 'unknown', owner: 'unknown', sharers: 'unknown', dirty: 'unknown', transientRefs: 'unknown', sourceAnchorRefs: 'unknown' },
    { recordId: 'c', agentRef: 'A2', status: 'unknown', reason: 'stale_snapshot_or_profile', sourceAnchorRefs: [] }] }],
  timeline: [{ agentRef: 'A0',
    ordered: [{ recordId: 'o1', status: 'observed', kind: 'write', lineRef: 'L0', time: 1, sourceAnchorRefs: [] }],
    unordered: [{ recordId: 'o2', status: 'unknown', reason: 'time_missing', kind: 'snoop', lineRef: 'L0', sourceAnchorRefs: [] }] }],
  litmus: [{ litmusId: 'LT', sourceAnchorRefs: ['ANC-LS'], allowedOutcomes: [{ r: 1 }], forbiddenOutcomes: [{ r: 0 }], results: [
    { litmusId: 'LT', observationId: 'x1', outcome: { r: 1 }, status: 'pass', reason: 'allowed_outcome' },
    { litmusId: 'LT', observationId: 'x2', outcome: { r: 0 }, status: 'fail', reason: 'forbidden_outcome_observed' },
    { litmusId: 'LT', observationId: 'x3', outcome: { r: 2 }, status: 'unknown', reason: 'outcome_not_listed' }] }] }

const host = new El('div')
const jumps = []
renderCoherency(doc, host, view, { current: 's1', jump: (a, k) => jumps.push([a, k]) })
const rowOf = (kind, id) => host.all(e => e.dataset.row === kind && e.dataset.id === id)[0]
const text = (e) => e.textContent

// normal: false/empty values are shown as values, not as 未判定
assert.match(text(rowOf('line-state', 'a')), /sharers=\(なし\) dirty=false/)
assert.match(text(rowOf('line-state', 'a')), /transient=未判定/)
// abnormal: unknown fields and stale rows never shown as values
const unknownRow = text(rowOf('line-state', 'b'))
assert.match(unknownRow, /状態=未判定 owner=未判定 sharers=未判定 dirty=未判定/)
assert.doesNotMatch(unknownRow, /false|\(なし\)/)
assert.match(text(rowOf('line-state', 'c')), /未判定 \(stale_snapshot_or_profile\)/)
// timeline: unordered ops are marked 未判定 and not given a time
assert.match(text(rowOf('timeline', 'o1')), /t=1 write L0/)
assert.match(text(rowOf('timeline-unordered', 'o2')), /順序未判定/)
assert.doesNotMatch(text(rowOf('timeline-unordered', 'o2')), /t=/)
// litmus: unknown is never pass/fail
const lit = id => host.all(e => e.dataset.row === 'litmus' && e.dataset.id === undefined && e.textContent.startsWith(id))[0]
assert.match(lit('x1').textContent, /許可outcome/)
assert.match(lit('x2').textContent, /禁止outcome/)
assert.match(lit('x3').textContent, /未判定 \(outcome_not_listed\)/)
assert.doesNotMatch(lit('x3').textContent, /許可|禁止/)
const expectRow = host.all(e => e.dataset.expect === 'litmus')[0]
assert.equal(expectRow.textContent, '期待 許可: {"r":1} / 禁止: {"r":0}')
const undefinedHost = new El('div')
renderCoherency(doc, undefinedHost, { ...view, litmus: [{ litmusId: 'LU', results: [] }] }, { current: 's1' })
assert.equal(undefinedHost.all(e => e.dataset.expect === 'litmus')[0].textContent, '期待 許可: 未判定 / 禁止: 未判定')
// jumps: missing anchors disabled; present anchors jump; litmus falls back to the litmus anchor
const btn = (row, k) => row.all(e => e.tag === 'button' && e.dataset.jump === k)[0]
assert.equal(btn(rowOf('line-state', 'b'), 'spec').disabled, true)
assert.match(btn(rowOf('line-state', 'b'), 'spec').textContent, /根拠なし/)
btn(rowOf('line-state', 'b'), 'spec').onclick()
assert.deepEqual(jumps, [])
btn(rowOf('line-state', 'a'), 'spec').onclick()
btn(lit('x1'), 'spec').onclick()
assert.deepEqual(jumps, [['ANC-S', 'spec'], ['ANC-LS', 'spec']])
// another snapshot than current: every jump disabled
renderCoherency(doc, host, view, { current: 's2' })
assert.ok(host.all(e => e.tag === 'button').every(b => b.disabled))
// abnormal payloads
renderCoherency(doc, host, {}, { current: 's1' })
assert.equal(host.children.length, 0)
assert.equal(acceptCoherencyResponse(null, 's1').ok, false)
assert.equal(acceptCoherencyResponse({ lines: [] }, 's1').ok, false)
assert.equal(acceptCoherencyResponse(view, 's2').reason, 'snapshot-mismatch')
assert.equal(acceptCoherencyResponse(view, 's1').ok, true)
// provenance: approval state and instance are shown; missing values show 未判定
const provHost = new El('div')
renderCoherency(doc, provHost, { ...view, timeline: [], litmus: [], lines: [{ lineRef: 'L1', rows: [
  { recordId: 'p', agentRef: 'A0', status: 'observed', state: 'M', owner: 'A0', sharers: [], dirty: true, transientRefs: [], sourceAnchorRefs: [], approvalState: 'approved', instancePath: 'top.u0' },
  { recordId: 'q', agentRef: 'A1', status: 'unknown', reason: 'ref_missing', sourceAnchorRefs: [] }] }] }, { current: 's1' })
assert.match(provHost.all(e => e.dataset.id === 'p')[0].textContent, /\[承認=approved instance=top\.u0\]/)
assert.match(provHost.all(e => e.dataset.id === 'q')[0].textContent, /\[承認=未判定 instance=未判定\]/)
// analysis: detected violations show invariant, line, agents and code; passing items show as pass; absent analysis is 未判定
const analysisView = { ...view, analysis: { lineCoherence: {
  model: [{ code: 'PROTOCOL_UNKNOWN' }],
  invariants: [{ invariant: 'INV-W', kind: 'single_writer', status: 'violation', lineRef: 'L0', agents: ['A0', 'A1'] },
    { invariant: 'O', kind: 'single_owner', status: 'pass', lineRef: 'L1' }],
  operations: [{ code: 'TRANSITION_UNDEFINED', status: 'undefined', kind: 'evict', lineRef: 'L0', phase: 'req' }],
  conflicts: { conflicts: [[0, 1]] }, declarations: [] },
  memoryOrdering: { status: 'unknown', barriers: [], outcomes: [] } } }
const aHost = new El('div')
renderCoherency(doc, aHost, analysisView, { current: 's1' })
const findings = aHost.all(e => e.dataset.row === 'finding')
assert.match(findings.find(e => e.dataset.status === 'violation').textContent, /不変条件 INV-W: violation invariant=INV-W line=L0 agents=A0,A1/)
assert.match(findings.find(e => e.dataset.status === 'pass').textContent, /line=L1/)
assert.equal(findings.find(e => e.dataset.code === 'TRANSITION_UNDEFINED').dataset.status, 'undefined')
assert.match(findings.find(e => e.dataset.code === 'TRANSITION_UNDEFINED').textContent, /kind=evict phase=req/)
assert.match(aHost.all(e => e.dataset.status === 'conflict')[0].textContent, /操作#0 と #1/)
assert.match(findings.find(e => e.dataset.code === 'PROTOCOL_UNKNOWN').textContent, /モデル: 未判定/)
assert.equal(findings.find(e => e.dataset.code === 'PROTOCOL_UNKNOWN').dataset.status, 'unknown')
const noAnalysis = new El('div')
renderCoherency(doc, noAnalysis, { ...view, analysis: { status: 'unknown', reason: 'model not stated' } }, { current: 's1' })
assert.equal(noAnalysis.all(e => e.dataset.analysisStatus === 'unknown')[0].textContent, '未判定: model not stated')
console.log('ok')
