import assert from 'node:assert/strict'
import {createAnchorResolver} from '../viewer/features/spec-rtl/anchor-resolver.mjs'
import {RecordStore} from '../viewer/state/record-store.mjs'

let version=0, selected=true, ready=0, reads=0
const pauses=[], ids=Array.from({length:10001},(_,i)=>i)
const read=createAnchorResolver({
  lookup:id=>{reads++;return {id,valid:id%2===0}},
  revision:()=>version,yieldControl:()=>new Promise(resolve=>pauses.push(resolve)),
  onReady:()=>ready++
})
const preview=read(ids,()=>selected)
assert.equal(preview.pending,true)
assert.equal(reads,64)
assert.equal(read(ids,()=>selected),preview)
while(pauses.length){pauses.shift()();await new Promise(r=>setImmediate(r))}
assert.equal(preview.pending,false)
assert.equal(preview.ranges.length,5001)
assert.equal(ready,1)
version++
const canceled=read(ids,()=>selected)
selected=false
pauses.shift()();await new Promise(r=>setImmediate(r))
assert.equal(canceled.canceled,true)
assert.equal(ready,1)
// A second selection can share the same immutable anchor IDs while the
// first selection's lookup is still yielding.
version++
let firstCurrent=true, secondCurrent=true
const shared=read(ids,()=>firstCurrent)
firstCurrent=false
assert.equal(read(ids,()=>secondCurrent),shared)
while(pauses.length){pauses.shift()();await new Promise(r=>setImmediate(r))}
assert.equal(shared.canceled,false)
assert.equal(shared.ranges.length,5001)
assert.equal(ready,2)
secondCurrent=false
const store=new RecordStore(), start=store.anchorVersion
store.set('A',{id:'A',kind:'Anchor'})
store.delete('A')
assert.equal(store.anchorVersion,start+2)
