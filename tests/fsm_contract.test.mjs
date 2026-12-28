import assert from 'node:assert/strict'
import {acceptResponse, fsmView, moveState, resultAfterFailure, selectionFor, transitionMatrix} from '../viewer/features/contracts/fsm-contract.mjs'

const entry = {id: 'FSM-A', status: 'ok',
  fsm: {id: 'FSM-A',
    states: [{id: 'S0', label: 'IDLE', initial: true, anchors: ['A1']}, {id: 'S1', label: 'RUN', initial: null, anchors: []}],
    transitions: [{id: 'T1', from: 'S0', to: 'S1', guard: 'G1', priority: 0, anchors: ['A2']},
                  {id: 'T2', from: 'S0', to: 'S1', guard: null, priority: null, anchors: []}]},
  coreDiagnostics: {'priority-missing': {state: 'issue', refs: ['T2']}}}
const layout = {fsmRef: 'FSM-A', layoutRevision: 0, nodePositions: {S0: {x: 0, y: 0}}, edgeRoutes: {}, viewport: {x: 0, y: 0, zoom: 1}}

// normal: IDs and digest survive a layout move
const before = fsmView(entry, layout)
const moved = fsmView(entry, moveState(layout, 'S0', 40))
assert.deepEqual(moved.edges.map(e => e.id), before.edges.map(e => e.id))
assert.deepEqual(moved.states.map(s => s.id), before.states.map(s => s.id))
assert.equal(moved.digest, before.digest)
assert.equal(moved.states[0].x, 40)
assert.equal(moveState(layout, 'S0', 40).layoutRevision, 1)

// unknown is shown as unknown, never as a determined value
const t2 = before.edges.find(e => e.id === 'T2')
assert.equal(t2.priorityText, '未判定'); assert.equal(t2.guardText, '未判定')
assert.equal(before.edges.find(e => e.id === 'T1').priorityText, '0')
const diag = Object.fromEntries(before.diagnostics.map(d => [d.kind, d]))
assert.equal(diag['priority-missing'].state, 'issue'); assert.deepEqual(diag['priority-missing'].refs, ['T2'])
assert.equal(diag.reachability.state, 'unknown'); assert.equal(diag['guard-overlap'].state, 'unknown')

// abnormal: invalid entry and absent Core result
const bad = fsmView({id: 'X', status: 'invalid', reason: 'boom', fsm: null}, layout)
assert.equal(bad.status, 'invalid'); assert.equal(bad.reason, 'boom')
assert.ok(bad.diagnostics.every(d => d.state === 'unknown'))
assert.ok(fsmView({...entry, coreDiagnostics: undefined}, layout).diagnostics.every(d => d.state === 'unknown'))
assert.equal(fsmView(null, layout).status, 'invalid')

// failed reload: keep the last result for the same snapshot, drop it for another snapshot
const previous = {snapshotId: 'a', profileId: 'p', status: 'ok', fsms: []}
assert.equal(resultAfterFailure(previous, 'a'), previous)
assert.equal(resultAfterFailure(previous, 'b'), null)
assert.equal(resultAfterFailure(null, 'a'), null)

// version / profile mismatch and late response are rejected
assert.equal(acceptResponse({snapshotId: 'a', profileId: 'p'}, 'a', 'p').ok, true)
assert.equal(acceptResponse({snapshotId: 'b', profileId: 'p'}, 'a', 'p').reason, 'snapshot-mismatch')
assert.equal(acceptResponse({snapshotId: 'a', profileId: 'q'}, 'a', 'p').reason, 'profile-mismatch')
assert.equal(acceptResponse(null, 'a').ok, false)
const selected = {fsmId: 'FSM-A', kind: 'edge', id: 'T1'}
assert.deepEqual(selectionFor(selected, 'FSM-A'), selected)
assert.equal(selectionFor(selected, 'FSM-B'), null)
assert.equal(selectionFor(null, 'FSM-A'), null)

// state x event matrix: transitions land on their pair, unlisted pairs stay 未判定
const matrixFsm = {states: [{id: 'S0', label: 'IDLE'}, {id: 'S1'}],
  transitions: [{id: 'T1', from: 'S0', to: 'S1', event: 'start'}, {id: 'T2', from: 'S0', to: 'S1', event: 'start'},
                {id: 'T3', from: 'S1', to: 'S0'}]}
const matrix = transitionMatrix(matrixFsm)
assert.deepEqual(matrix.events.map(e => e.label), ['start', '未判定'])
assert.deepEqual(matrix.rows[0].cells.map(c => c.text), ['T1, T2', '未判定'])
assert.deepEqual(matrix.rows[1].cells.map(c => c.transitions), [[], ['T3']])
assert.equal(matrix.rows[1].label, 'S1')
assert.deepEqual(transitionMatrix({states: [], transitions: []}).rows, [])
console.log('fsm contract gui ok')
