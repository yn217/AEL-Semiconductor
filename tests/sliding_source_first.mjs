import assert from 'node:assert/strict'
import {slidingSourceFirst} from '../viewer/features/spec-rtl/source-window.mjs'

assert.equal(slidingSourceFirst(1,132,10000,192,1),132)
assert.equal(slidingSourceFirst(161,175,10000,192,-1),1)
assert.equal(slidingSourceFirst(321,510,10000,192,-1),319)
assert.equal(slidingSourceFirst(9809,9999,10000,192,1),9809)
assert.equal(slidingSourceFirst(1,1,100,192,1),1)
for(let anchor=161;anchor<353;anchor++){
  const first=slidingSourceFirst(161,anchor,10000,192,-1)
  assert.ok(first<=anchor&&anchor<first+192)
}
console.log('Sliding source windows: PASS')
