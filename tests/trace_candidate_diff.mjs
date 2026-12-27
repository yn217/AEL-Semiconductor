import assert from 'node:assert/strict'
import {traceCandidateDiff} from '../viewer/features/gap-review/trace-candidate-diff.mjs'

const base={id:'TR-1',from:{id:'REQ-1',fieldId:'F1'},to:{id:'RTL-1'},relation:'implemented_by',
  role:'guard',anchors:[{anchorId:'A1',role:'guard',order:0},{anchorId:'A2',role:'effect',order:1}]}
assert.deepEqual(traceCandidateDiff(base,{...base,id:'TR-2',anchors:[...base.anchors].reverse()}),[])
const candidate={...base,id:'TR-2',to:{id:'RTL-2'},anchors:[{anchorId:'A1',role:'effect',order:0}]}
const changes=traceCandidateDiff(base,candidate)
assert.deepEqual(changes.map(c=>c.field),['to','anchors'])
assert.equal(changes[1].old.length,2)
assert.equal(changes[1].new[0].role,'effect')
assert.equal(base.anchors[0].role,'guard')
console.log('Trace candidate comparison OK')
