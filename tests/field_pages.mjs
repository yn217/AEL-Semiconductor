import assert from 'node:assert/strict'
import {hasCheckerObservation,observationKinds} from '../viewer/services/field-pages.mjs'
assert.equal(hasCheckerObservation(['test','uvm']),false)
assert.equal(hasCheckerObservation(['test','sva']),true)
assert.equal(hasCheckerObservation(['checker']),true)
{
  const records=new Map([['bad',{valid:false,artifact:'S'}],['good',{valid:true,artifact:'T'}],
    ['S',{artifactKind:'sva'}],['T',{artifactKind:'test'}]])
  assert.equal(hasCheckerObservation(observationKinds(['bad','good'],id=>records.get(id))),false)
}
import {fieldPage,itemPosition,tracesForField,checkpointEntries,observedSummaries,verificationSummaries,
  projectedFieldPage,traceAnchorPage,listMembership} from '../viewer/services/field-pages.mjs'

const links=Array.from({length:47},(_,i)=>i)
const first=fieldPage(links), second=fieldPage(links,20), last=fieldPage(links,40)
assert.deepEqual([...first.items,...second.items,...last.items],links)
assert.equal(first.previous,null)
assert.equal(second.previous,0)
assert.equal(last.next,null)
assert.equal(fieldPage(links,1000).start,40)
assert.equal(fieldPage([]).total,0)
// Checkpoint navigation reuses the snapshot index on repeated selections.
let checkpointReads=0
const checkpoints=new Proxy(Array.from({length:100000},(_,i)=>({id:'CP-'+i})),{
  get(target,key,receiver){
    if(typeof key==='string'&&/^\d+$/.test(key))checkpointReads++
    return Reflect.get(target,key,receiver)
  }
})
assert.equal(itemPosition(checkpoints,'CP-99999'),99999)
const indexedReads=checkpointReads
for(let i=0;i<100;i++)assert.equal(itemPosition(checkpoints,'CP-'+(99999-i)),99999-i)
assert.equal(itemPosition(checkpoints,'missing'),-1)
assert.equal(checkpointReads,indexedReads)
const traces=[{from:{fieldId:'A'}},{from:{fieldId:'B'}}]
assert.equal(tracesForField(traces,'A').length,1)
traces.push({from:{fieldId:'A'}})
assert.equal(tracesForField(traces,'A').length,2)
assert.deepEqual(tracesForField(traces,'C'),[])
// Repeated page arrivals must inspect only the newly appended traces.
const growing=[]
let reads=0
const watched=new Proxy(growing,{get(target,key,receiver){
  if(typeof key==='string'&&/^\d+$/.test(key))reads++
  return Reflect.get(target,key,receiver)
}})
for(let i=0;i<10000;i++){
  growing.push({from:{fieldId:i%2?'B':'A'}})
  tracesForField(watched,'A')
}
assert.equal(reads,10000)
assert.equal(tracesForField(watched,'B').length,5000)
growing.length=0
assert.deepEqual(tracesForField(watched,'A'),[])
growing.push({from:{fieldId:'C'}})
assert.equal(tracesForField(watched,'C').length,1)
const anchors=new Map(Array.from({length:50000},(_,i)=>[String(i),{id:String(i),valid:true}]))
let projected=0
const project=id=>{projected++;const a=anchors.get(id);return a?.valid?[a]:[]}
const ids=Array.from(anchors.keys())
assert.equal(projectedFieldPage(ids,40,1,project).items[0].id,'40')
projectedFieldPage(ids,100,1,project)
ids.push('missing');projectedFieldPage(ids,0,1,project)
assert.equal(projected,50001)
anchors.get('0').valid=false
assert.equal(projectedFieldPage(ids,0,2,project).items[0].id,'1')
const traceList=[{reviewState:'candidate',anchors:[{anchorId:'1'}]},
  {reviewState:'approved',anchors:[{anchorId:'1'},{anchorId:'missing'}]}]
const lookup=id=>anchors.get(id)
const page=traceAnchorPage(traceList,0,1,lookup)
assert.equal(page.total,2);assert.equal(page.approved.has('1'),true)
traceList.push({reviewState:'approved',anchors:[{anchorId:'2'}]})
assert.equal(traceAnchorPage(traceList,0,1,lookup).total,3)
const members=['1'];assert.equal(listMembership(members,1).has('1'),true)
members.push('2');assert.equal(listMembership(members,1).has('2'),true)
const fields=new Map(Array.from({length:100000},(_,i)=>['CP-'+i,[i]]))
const summaries=new Map(Array.from({length:100000},(_,i)=>['observed/CP-'+i,{field:'CP-'+i}]))
for(const map of [fields,summaries]){
  map.entries=map.values=map[Symbol.iterator]=()=>{throw Error('Unrelated fields enumerated')}
}
assert.deepEqual(checkpointEntries(fields,'CP-99999'),[['CP-99999',[99999]]])
assert.deepEqual(checkpointEntries(fields,'missing'),[])
assert.deepEqual(observedSummaries(summaries,'CP-99999'),[{field:'CP-99999'}])
assert.deepEqual(observedSummaries(summaries,'missing'),[])
const observed={kind:'observed',field:'CP-1'}, stimulus={kind:'stimulus',field:'CP-1'}
const mixed=new Map([['observed/CP-1',observed],['stimulus/CP-1',stimulus]])
assert.deepEqual([...verificationSummaries(mixed,null)], [observed])
assert.deepEqual([...verificationSummaries(mixed,null,true)], [observed,stimulus])
mixed.values=()=>{throw Error('Unrelated fields enumerated')}
assert.deepEqual([...verificationSummaries(mixed,'CP-1',true)], [observed,stimulus])
assert.deepEqual([...verificationSummaries(mixed,'missing',true)], [])
console.log('Verification field pages OK')
