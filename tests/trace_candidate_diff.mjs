import assert from 'node:assert/strict'
import {traceCandidateDiff} from '../viewer/features/gap-review/trace-candidate-diff.mjs'

const base = {
  id: 'TR-1', from: {id: 'REQ-1', fieldId: 'f'}, to: {id: 'RTL-1'}, relation: 'implemented_by', role: 'impl',
  anchors: [{anchorId: 'A-1', role: 'range', order: 1}, {anchorId: 'A-2', role: 'range', order: 2}],
  revision: 1, owner: 'a', rationale: 'x', targetDigest: 'old',
}

assert.deepEqual(traceCandidateDiff(base, structuredClone(base)), [])
assert.deepEqual(traceCandidateDiff(base, {...base, id: 'TR-2', revision: 2, owner: 'b', targetDigest: 'new', rationale: 'y'}), [])

const moved = {...structuredClone(base), anchors: [{anchorId: 'A-3', role: 'range', order: 1}]}
assert.deepEqual(traceCandidateDiff(base, moved).map(c => c.field), ['anchors'])

const reordered = {...structuredClone(base), anchors: [...base.anchors].reverse().map((a, i) => ({...a, order: i + 1}))}
assert.deepEqual(traceCandidateDiff(base, reordered).map(c => c.field), ['anchors'])

const retargeted = {...structuredClone(base), to: {id: 'RTL-2'}, relation: 'verified_by'}
assert.deepEqual(traceCandidateDiff(base, retargeted).map(c => c.field), ['to', 'relation'])

const field = {...structuredClone(base), from: {id: 'REQ-1', fieldId: 'g'}}
assert.deepEqual(traceCandidateDiff(base, field).map(c => c.field), ['from'])

assert.deepEqual(traceCandidateDiff(null, base), [])
assert.deepEqual(traceCandidateDiff(base, undefined), [])

console.log('trace_candidate_diff: OK')
