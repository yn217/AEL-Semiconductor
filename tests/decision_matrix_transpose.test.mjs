import assert from 'node:assert/strict'
import {transposeDecisionMatrix} from '../viewer/features/decision-table/decision-preview.mjs'

const bucket={count:2,states:{unknown:2},first:{id:'cell'}}
const original={cells:new Map([['full\x001',bucket]]),rowValues:['full'],colValues:['1'],
  start:100n,scanned:200n,total:1000n,complete:false,stopped:true}
const transposed=transposeDecisionMatrix(original)
assert.equal(transposed.cells.get('1\x00full'),bucket)
assert.deepEqual(transposed.rowValues,['1'])
assert.equal(transposed.scanned,200n)
assert.equal(transposed.complete,false)
assert.deepEqual(transposeDecisionMatrix(transposed),original)
assert.throws(()=>transposeDecisionMatrix({...original,cells:new Map([['invalid',bucket]])}))
