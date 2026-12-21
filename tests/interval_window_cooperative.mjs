import assert from 'node:assert/strict'
import {createIntervalWindow,createIntervalWindowCooperatively} from '../viewer/interval-window.mjs'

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
for(const first of [0,1,500,9000,16999,18000]){
  const expected=syncIndex.query(first,first+10).map(r=>r.ordinal)
  assert.deepEqual(asyncIndex.query(first,first+10).map(r=>r.ordinal),expected)
  assert.deepEqual([...asyncIndex.iterate(first,first+10)].map(r=>r.ordinal),expected)
  assert.deepEqual([...orderedIndex.iterate(first,first+10)].map(r=>r.ordinal),expected)
}
let cancelled=false
await assert.rejects(createIntervalWindowCooperatively(rows,async()=>{cancelled=true},()=>cancelled),/cancelled/)
console.log('Cooperative interval windows: PASS')
