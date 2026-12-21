import assert from 'node:assert/strict'
import {createAnchorResolver} from '../viewer/anchor-resolver.mjs'
import {RecordStore} from '../viewer/record-store.mjs'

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
const store=new RecordStore(), start=store.anchorVersion
store.set('A',{id:'A',kind:'Anchor'})
store.delete('A')
assert.equal(store.anchorVersion,start+2)
