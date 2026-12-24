import assert from 'node:assert/strict'
import {createIntervalWindow} from '../viewer/rendering/interval-window.mjs'

let seed=17
function random(n){seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed%n}
const rows=Array.from({length:3000},(_,ordinal)=>{
  const start=1+random(5000)
  return {start,end:start+random(300),ordinal}
})
const index=createIntervalWindow(rows)
for(let i=0;i<200;i++){
  const first=1+random(5300),last=first+random(100)
  assert.deepEqual(index.query(first,last),rows.filter(r=>r.start<=last&&r.end>=first))
  assert.deepEqual([...index.iterate(first,last)],index.query(first,last))
}
assert.deepEqual(index.query(10,9),[])
assert.deepEqual(createIntervalWindow([]).query(1,1),[])
let reads=0
const long=Array.from({length:100000},(_,ordinal)=>({
  get start(){reads++;return ordinal+1},end:ordinal===0?1000000:ordinal+1,ordinal
}))
const sparse=createIntervalWindow(long)
reads=0
assert.deepEqual(sparse.query(99999,99999).map(r=>r.ordinal),[0,99998])
assert.ok(reads<200,'sparse query must skip expired subtrees')
const dense=createIntervalWindow(Array.from({length:100000},(_,ordinal)=>({
  get start(){reads++;return 100000-ordinal},end:100001,ordinal
})))
reads=0
const visible=[]
for(const row of dense.iterate(100000,100000)){
  visible.push(row.ordinal)
  if(visible.length===8)break
}
assert.deepEqual(visible,[0,1,2,3,4,5,6,7])
assert.ok(reads<500,'visible endpoint budget must not materialize all overlaps')
console.log('Interval window checks passed')
