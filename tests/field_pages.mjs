import assert from 'node:assert/strict'
import {fieldPage,tracesForField,checkpointEntries,observedSummaries} from '../viewer/field-pages.mjs'

const links=Array.from({length:47},(_,i)=>i)
const first=fieldPage(links), second=fieldPage(links,20), last=fieldPage(links,40)
assert.deepEqual([...first.items,...second.items,...last.items],links)
assert.equal(first.previous,null)
assert.equal(second.previous,0)
assert.equal(last.next,null)
assert.equal(fieldPage(links,1000).start,40)
assert.equal(fieldPage([]).total,0)
const traces=[{from:{fieldId:'A'}},{from:{fieldId:'B'}}]
assert.equal(tracesForField(traces,'A').length,1)
traces.push({from:{fieldId:'A'}})
assert.equal(tracesForField(traces,'A').length,2)
assert.deepEqual(tracesForField(traces,'C'),[])
const fields=new Map(Array.from({length:100000},(_,i)=>['CP-'+i,[i]]))
const summaries=new Map(Array.from({length:100000},(_,i)=>['observed/CP-'+i,{field:'CP-'+i}]))
for(const map of [fields,summaries]){
  map.entries=map.values=map[Symbol.iterator]=()=>{throw Error('Unrelated fields enumerated')}
}
assert.deepEqual(checkpointEntries(fields,'CP-99999'),[['CP-99999',[99999]]])
assert.deepEqual(checkpointEntries(fields,'missing'),[])
assert.deepEqual(observedSummaries(summaries,'CP-99999'),[{field:'CP-99999'}])
assert.deepEqual(observedSummaries(summaries,'missing'),[])
console.log('Verification field pages OK')
