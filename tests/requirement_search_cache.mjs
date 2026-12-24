import assert from 'node:assert/strict'
import {createRequirementSearcher,searchRequirements} from '../viewer/services/requirement-search.mjs'

const rows=Array.from({length:20000},(_,i)=>({id:'REQ-'+String(i).padStart(5,'0'),
  title:i%1000===0?'Rare FIFO '+i:'Common signal '+i}))
let reads=0
const observed=new Proxy(rows,{get(target,key,receiver){
  if(typeof key==='string'&&/^\d+$/.test(key))reads++
  return Reflect.get(target,key,receiver)
}})
const search=createRequirementSearcher(observed,true)
for(const query of ['rare','rare fifo','rare fifo 19','common','common signal 19999','absent','absent x','','REQ-001']){
  const result=await search(query)
  assert.deepEqual(result,await searchRequirements(rows,query,true))
  if(query==='rare')reads=0
  if(query==='rare fifo')assert.ok(reads<=20,'refinement should scan only previous matches')
}
assert.equal(await search('anything',()=>false),null)
let checks=0
assert.equal(await createRequirementSearcher(rows)('not found',()=>++checks<2),null)
// A capped first result must never hide a later matching row.
const capped=createRequirementSearcher(rows,true)
await capped('common')
assert.deepEqual(await capped('common signal 19999'),await searchRequirements(rows,'common signal 19999',true))
console.log('requirement search cache OK')
