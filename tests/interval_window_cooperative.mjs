import assert from 'node:assert/strict'
import {createIntervalWindow,createIntervalWindowCooperatively} from '../viewer/rendering/interval-window.mjs'

const rows=Array.from({length:17000},(_,ordinal)=>{
  const start=(ordinal*7919)%17000+1
  return {ordinal,start,end:start+(ordinal%19===0?500:3)}
})
let turns=0
const asyncIndex=await createIntervalWindowCooperatively(rows,async()=>{turns++})
const syncIndex=createIntervalWindow(rows)
assert.ok(turns>10)
const ordered=[...rows].sort((a,b)=>a.start-b.start||a.ordinal-b.ordinal)
let orderedTurns=0
const orderedIndex=await createIntervalWindowCooperatively(ordered,async()=>{orderedTurns++})
assert.ok(orderedTurns<turns,'ordered input should avoid merge passes')
// Exercise all radix digits, repeated starts and the general-sort fallback.
for(const sample of [
  Array.from({length:20000},(_,ordinal)=>({ordinal,start:Math.imul(ordinal,2654435761)>>>0,end:0})),
  Array.from({length:20000},(_,ordinal)=>({ordinal,start:(ordinal*73)%19,end:0})),
  ...[2**11,2**22,0xffffffff].map(boundary=>
    Array.from({length:5000},(_,ordinal)=>({ordinal,start:ordinal%2?boundary:boundary-1,end:0}))),
  Array.from({length:5000},(_,i)=>({ordinal:5000-i,start:(i*73)%19,end:0})),
  [{ordinal:0,start:2**32+3,end:0},{ordinal:1,start:2**32,end:0}]
]){
  for(const row of sample)row.end=row.start+2
  const actual=await createIntervalWindowCooperatively(sample,async()=>{})
  const expected=createIntervalWindow(sample)
  for(const first of [0,5,18,2**31,2**32,2**32+4]){
    assert.deepEqual([...actual.iterate(first,first+1)].map(r=>r.ordinal),
      [...expected.iterate(first,first+1)].map(r=>r.ordinal))
  }
}
for(const first of [0,1,500,9000,16999,18000]){
  const expected=syncIndex.query(first,first+10).map(r=>r.ordinal)
  assert.deepEqual(asyncIndex.query(first,first+10).map(r=>r.ordinal),expected)
  assert.deepEqual([...asyncIndex.iterate(first,first+10)].map(r=>r.ordinal),expected)
  assert.deepEqual([...orderedIndex.iterate(first,first+10)].map(r=>r.ordinal),expected)
}
let cancelled=false
await assert.rejects(createIntervalWindowCooperatively(rows,async()=>{cancelled=true},()=>cancelled),/cancelled/)
console.log('Cooperative interval windows: PASS')
