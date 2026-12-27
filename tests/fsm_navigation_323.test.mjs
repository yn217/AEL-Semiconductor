import assert from 'node:assert/strict'
import { resolveFsmReveal, fsmView, moveState, acceptResponse } from '../viewer/features/contracts/fsm-contract.mjs'
import { selectionSync } from '../viewer/features/operation-combination/fsm-editor.mjs'

const entry = { id: 'F1', status: 'ok', fsm: { id: 'F1',
  states: [{ id: 'IDLE', anchors: ['A-idle'] }, { id: 'RUN', anchors: [] }],
  transitions: [{ id: 'T1', from: 'IDLE', to: 'RUN', anchors: ['A-spec', 'A-rtl', 'A-sva'] }] } }
const result = { snapshotId: 'S1', profileId: 'P1', fsms: [entry] }
const scope = { snapshotId: 'S1', profileId: 'P1' }
for (const anchorId of ['A-spec', 'A-rtl', 'A-sva']) {
  const selected = resolveFsmReveal(result, { ...scope, anchorId })
  assert.deepEqual(selected, { fsmId: 'F1', kind: 'edge', id: 'T1' })
  assert.deepEqual(selectionSync(entry.fsm, selected).anchors, ['A-spec', 'A-rtl', 'A-sva'])
}
assert.equal(resolveFsmReveal(result, { ...scope, anchorId: 'missing' }), null)
assert.equal(resolveFsmReveal(result, { ...scope, snapshotId: 'S2', anchorId: 'A-spec' }), null)
assert.equal(resolveFsmReveal(result, { ...scope, profileId: 'P2', anchorId: 'A-spec' }), null)
const ambiguous = { ...result, fsms: [entry, { ...entry, id: 'F2' }] }
assert.equal(resolveFsmReveal(ambiguous, { ...scope, anchorId: 'A-spec' }), null)
assert.equal(resolveFsmReveal(ambiguous, { ...scope, fsmId: 'F2', anchorId: 'A-spec' }).fsmId, 'F2')
assert.equal(acceptResponse(result, 'S1', 'P2').ok, false)
const layout = { fsmRef: 'F1', layoutRevision: 0, nodePositions: { IDLE: { x: 0, y: 0 } },
  edgeRoutes: {}, viewport: { x: 0, y: 0, zoom: 1 } }
assert.equal(fsmView(entry, moveState(layout, 'IDLE', 40)).digest, fsmView(entry, layout).digest)
