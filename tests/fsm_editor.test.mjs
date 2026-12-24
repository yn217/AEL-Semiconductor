import assert from 'node:assert/strict'
import * as m from '../viewer/features/operation-combination/fsm-editor.mjs'

const fsm = {
  states: [{ id: 'S0', label: 'IDLE_WAITING_FOR_START_COMMAND', initial: true, anchors: ['A1'] }, { id: 'S1', label: 'RUN' }],
  transitions: [
    { id: 'T1', from: 'S0', to: 'S1', guard: 'start', priority: 1, action: 'go', anchors: ['A2'] },
    { id: 'T2', from: 'S0', to: 'S1', guard: 'start && !reset' },
    { id: 'T3', from: 'S1', to: 'S0', guard: 'done' },
    { id: 'T4', from: 'S1', to: 'S1' },
  ],
}
const edges = Object.fromEntries(m.edgeViews(fsm).map(e => [e.id, e]))
assert.equal(edges.T4.selfLoop, true)
assert.equal(edges.T4.direction, 'self')
assert.match(edges.T4.label, /guard未定/)
assert.deepEqual([edges.T1.ordinal, edges.T2.ordinal, edges.T3.ordinal], [1, 2, null])
assert.equal(edges.T1.hasReverse, true)
assert.equal(edges.T1.direction, 'S0→S1')
assert.ok([...m.stateViews(fsm)[0].label].length <= 12)

const row = m.tableRow(fsm, { kind: 'edge', id: 'T1' })
assert.equal(row.guard, 'start'); assert.equal(row.action, 'go')
assert.equal(m.tableRow(fsm, { kind: 'edge', id: 'T2' }).priority, null)
assert.equal(m.tableRow(fsm, { kind: 'edge', id: 'NOPE' }), null)
assert.deepEqual(m.tableRow(fsm, { kind: 'state', id: 'S1' }).transitions, ['T1', 'T2', 'T3', 'T4'])
const sync = m.selectionSync(fsm, { kind: 'edge', id: 'T1' })
assert.equal(sync.tableRowId, 'T1'); assert.deepEqual(sync.event.detail.anchors, ['A2'])
assert.equal(m.selectionSync(fsm, { kind: 'edge', id: 'NOPE' }).selection, null)

const digest = m.semanticDigest(fsm)
let layout = { layoutRevision: 0, nodePositions: { S0: { x: 0, y: 0 }, S1: { x: 5, y: 9 } }, viewport: { x: 0, y: 0, zoom: 1 } }
for (const op of [{ type: 'move', id: 'S0', x: 3, y: 4 }, { type: 'align', ids: ['S0', 'S1'], axis: 'y' },
  { type: 'zoom', zoom: 2 }, { type: 'pan', dx: 5, dy: 1 }]) layout = m.applyLayout(layout, op)
assert.equal(layout.layoutRevision, 4)
assert.equal(layout.nodePositions.S1.y, 4)
assert.equal(layout.viewport.zoom, 2)
assert.equal(m.semanticDigest(fsm), digest)
assert.throws(() => m.applyLayout(layout, { type: 'rename' }))

const denied = m.semanticEdit('view', fsm, { id: 'T1', patch: { guard: 'x' } })
assert.equal(denied.ok, false); assert.equal(denied.fsm, fsm)
const drafted = m.semanticEdit('draft', fsm, { id: 'T1', patch: { guard: 'x' } })
assert.equal(drafted.ok && drafted.draft, true)
assert.equal(fsm.transitions[0].guard, 'start')
assert.notEqual(m.semanticDigest(drafted.fsm), digest)

assert.equal(m.requestDelete('view', fsm, { kind: 'state', id: 'S1' }).ok, false)
const del = m.requestDelete('draft', fsm, { kind: 'state', id: 'S1' })
assert.equal(del.requiresConfirm, true); assert.deepEqual(del.impact.edges, ['T1', 'T2', 'T3', 'T4'])

const diag = m.diagnosticsView({ 'guard-overlap': { state: 'issue', refs: ['T1', 'T2'] }, reachability: { state: 'bogus' } })
assert.equal(diag.length, 5)
assert.equal(diag.find(d => d.kind === 'guard-overlap').state, 'issue')
assert.equal(diag.find(d => d.kind === 'reachability').state, 'unknown')
assert.equal(diag.find(d => d.kind === 'priority-missing').state, 'unknown')
assert.deepEqual(m.diagnosticsView(null).map(d => d.state), Array(5).fill('unknown'))
console.log('FSM editor: PASS')
