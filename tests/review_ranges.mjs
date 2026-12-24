import assert from 'node:assert/strict'
import {reconcileRanges} from '../viewer/features/gap-review/review-ranges.mjs'

const first=reconcileRanges([],['ANC-A','ANC-B'],['26:3-26:46'])
first[0].role='admission'
first[2].role='state_update'
const reordered=[first[2],first[0],first[1]]
const next=reconcileRanges(reordered,['ANC-A','ANC-C'],['26:3-26:46'])
assert.deepEqual(next.map(x=>x.key),['span:26:3-26:46','anchor:ANC-A','anchor:ANC-C'])
assert.deepEqual(next.map(x=>x.role),['state_update','admission',null])
assert.equal(reconcileRanges(next,['ANC-A','ANC-A'],['26:3-26:46']).length,2)
console.log('review range checks passed')
