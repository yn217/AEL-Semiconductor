import assert from 'node:assert/strict'
import {appendFrameBatches} from '../viewer/frame-batch.js'

const frames=[], seen=[]
let active=true
const done=appendFrameBatches([1,2,3,4,5], batch=>seen.push(batch), ()=>active, fn=>frames.push(fn), 2)
assert.deepEqual(seen,[[1,2]])
frames.shift()()
assert.deepEqual(seen,[[1,2],[3,4]])
active=false
frames.shift()()
assert.equal(await done,false)
assert.equal(seen.length,2)
const empty=await appendFrameBatches([],()=>assert.fail(),()=>true,fn=>frames.push(fn))
assert.equal(empty,true)
assert.throws(()=>appendFrameBatches([],()=>{},()=>true,()=>{},0),RangeError)
console.log('Frame batches: PASS')
