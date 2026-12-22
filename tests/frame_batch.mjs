import assert from 'node:assert/strict'
import {appendFrameBatches} from '../viewer/services/frame-batch.js'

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
function simulate(duration){
  const frames=[],sizes=[]
  let time=0
  const done=appendFrameBatches(Array(100).fill(0),batch=>sizes.push(batch.length),
    ()=>true,fn=>frames.push(fn),80,()=>{time+=duration;return time})
  while(frames.length)frames.shift()()
  return {done,sizes}
}
const fast=simulate(1), slow=simulate(10)
assert.equal(await fast.done,true)
assert.deepEqual(fast.sizes,[20,40,40])
assert.equal(await slow.done,true)
assert.deepEqual(slow.sizes.slice(0,3),[20,10,5])
assert.equal(slow.sizes.reduce((a,b)=>a+b,0),100)
let current=true
assert.equal(await appendFrameBatches([1],()=>{current=false},()=>current,()=>{}),false)
console.log('Frame batches: PASS')
