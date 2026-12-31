import assert from 'node:assert/strict'
import {RecordStore} from '../viewer/state/record-store.mjs'

// Reverse source links follow the catalog through replacement and removal.
{
  const db=await RecordStore.create([{id:'R',kind:'Requirement',sourceAnchors:['A','A','B']}])
  assert.deepEqual([...db.sourceOwnersFor('A')].map(r=>r.id),['R'])
  db.set('R',{id:'R',kind:'Requirement',sourceAnchors:['C']})
  assert.deepEqual([...db.sourceOwnersFor('A')],[])
  assert.deepEqual([...db.sourceOwnersFor('C')].map(r=>r.id),['R'])
  db.delete('R');assert.deepEqual([...db.sourceOwnersFor('C')],[])
  db.set('R',{id:'R',kind:'Requirement',sourceAnchors:['C']})
  db.clear();assert.deepEqual([...db.sourceOwnersFor('C')],[])
}
const rows=Array.from({length:100000},(_,i)=>({id:'A'+i,kind:'Anchor',artifact:'F'+(i%100)}))
rows.push({id:'P',kind:'VerificationPattern',requirements:['R']},
  {id:'F1',kind:'Artifact',artifactKind:'rtl'})
const db=new RecordStore(rows)
let yields=0, progress=[]
const sliced=await RecordStore.create(rows,{budgetMs:0,
  yieldControl:async()=>{yields++},onProgress:(...args)=>progress.push(args)})
const controller=new AbortController(),seen=[]
await assert.rejects(RecordStore.create(rows,{signal:controller.signal,onRecord:record=>{
  seen.push(record.id);if(seen.length===1)controller.abort()
}}),error=>error.name==='AbortError')
assert.ok(seen.length<=256)
assert.ok(yields>0)
assert.equal(progress.length,yields)
assert.equal(sliced.size,db.size)
assert.equal(Array.from(sliced.anchorsFor('F1')).length,1000)
assert.equal(Array.from(sliced.patternsFor('R'))[0].id,'P')
const duplicate=await RecordStore.create([{id:'D',kind:'Anchor',artifact:'old'},
  {id:'D',kind:'Anchor',artifact:'new'}])
assert.equal(Array.from(duplicate.anchorsFor('old')).length,0)
assert.equal(Array.from(duplicate.anchorsFor('new')).length,1)
assert.equal(Array.from(db.anchorsFor('F1')).length,1000)
assert.equal(Array.from(db.patternsFor('R'))[0].id,'P')
assert.equal(Array.from(db.destinationsFor(['rtl']))[0].id,'F1')
db.set('A1',{id:'A1',kind:'Anchor',artifact:'OTHER'})
assert.equal(Array.from(db.anchorsFor('F1')).length,999)
assert.equal(Array.from(db.anchorsFor('OTHER')).length,1)
db.delete('P')
assert.equal(Array.from(db.patternsFor('R')).length,0)
db.set('RTL-FIFO',{id:'RTL-FIFO',title:'FIFO write guard',kind:'Artifact',artifactKind:'rtl'})
assert.equal((await db.searchDestinations(['rtl'],'writ',()=>true))[0].id,'RTL-FIFO')
assert.equal((await db.searchDestinations(['rtl'],'rtl-f',()=>true))[0].id,'RTL-FIFO')
const cached=db.searchIndexes.get('rtl')
db.set('P2',{id:'P2',kind:'VerificationPattern',title:'Pattern',requirements:['R']})
assert.equal(db.searchIndexes.get('rtl'),cached)
db.set('RTL-FIFO',{id:'RTL-FIFO',title:'FIFO write guard',kind:'Artifact',artifactKind:'rtl',revision:2})
assert.equal(db.searchIndexes.get('rtl'),cached)
assert.equal((await db.searchDestinations(['rtl'],'writ',()=>true))[0].revision,2)
db.delete('P2')
assert.equal(db.searchIndexes.get('rtl'),cached)
db.set('ANC-NEW',{id:'ANC-NEW',kind:'Anchor',artifact:'RTL-FIFO'})
assert.equal(db.searchIndexes.get('rtl'),cached)
assert.equal((await db.searchDestinations(['rtl'],'writ',()=>true))[0].id,'RTL-FIFO')
db.delete('ANC-NEW')
assert.equal(db.searchIndexes.get('rtl'),cached)
assert.deepEqual(await db.searchDestinations(['rtl'],'fifo',()=>true,()=>false),[])
db.delete('RTL-FIFO')
assert.equal(db.searchIndexes.size,0)
assert.deepEqual(await db.searchDestinations(['rtl'],'writ',()=>true),[])
const large=new RecordStore(Array.from({length:5000},(_,i)=>({
  id:'RTL-'+i,kind:'Artifact',artifactKind:'rtl',title:'signal '+i
})))
setTimeout(()=>large.set('P',{id:'P',kind:'VerificationPattern',title:'new pattern'}),0)
assert.equal((await large.searchDestinations(['rtl'],'signal 4999',()=>true))[0].id,'RTL-4999')
const rtlIndex=large.searchIndexes.get('rtl')
large.set('P',{id:'P',kind:'VerificationPattern',title:'renamed pattern'})
assert.equal(large.searchIndexes.get('rtl'),rtlIndex)
large.set('RTL-4999',{id:'RTL-4999',kind:'Artifact',artifactKind:'rtl',title:'renamed signal'})
assert.equal(large.searchIndexes.has('rtl'),false)
assert.equal((await large.searchDestinations(['rtl'],'renamed',()=>true))[0].id,'RTL-4999')
// Clearing a snapshot must also invalidate searches still building an index.
const clearing=new RecordStore(Array.from({length:5000},(_,i)=>({
  id:'F'+i,kind:'Artifact',artifactKind:'rtl',title:'fifo '+i
})))
clearing.set('A',{id:'A',kind:'Anchor',artifact:'F0'})
clearing.set('P',{id:'P',kind:'VerificationPattern',requirements:['R']})
const pending=clearing.searchDestinations(['rtl'],'fifo',()=>true)
clearing.clear()
assert.deepEqual(await pending,[])
assert.equal(clearing.size,0)
assert.equal([...clearing.anchorsFor('F0')].length,0)
assert.equal([...clearing.patternsFor('R')].length,0)
assert.equal([...clearing.destinationsFor(['rtl'])].length,0)
clearing.set('NEW',{id:'NEW',kind:'Artifact',artifactKind:'rtl',title:'fifo new'})
assert.equal((await clearing.searchDestinations(['rtl'],'fifo',()=>true))[0].id,'NEW')

// Overflow must retain complete search semantics without caching an unbounded index.
const words=Array.from({length:1000},(_,i)=>'term'+i).join(' ')
const overflow=new RecordStore(Array.from({length:251},(_,i)=>({
  id:'BIG-'+i,kind:'Artifact',artifactKind:'rtl',title:words+' unique'+i
})))
assert.equal((await overflow.searchDestinations(['rtl'],'unique250',()=>true))[0].id,'BIG-250')
assert.equal(await overflow.searchIndexes.get('rtl'),null)
assert.deepEqual(await overflow.searchDestinations(['rtl'],'',()=>true,()=>false),[])
console.log('Record store: PASS')
