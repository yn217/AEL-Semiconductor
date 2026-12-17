import assert from 'node:assert/strict'
import {RecordStore} from '../viewer/record-store.mjs'
const rows=Array.from({length:100000},(_,i)=>({id:'A'+i,kind:'Anchor',artifact:'F'+(i%100)}))
rows.push({id:'P',kind:'VerificationPattern',requirements:['R']},
  {id:'F1',kind:'Artifact',artifactKind:'rtl'})
const db=new RecordStore(rows)
let yields=0, progress=[]
const sliced=await RecordStore.create(rows,{budgetMs:0,
  yieldControl:async()=>{yields++},onProgress:(...args)=>progress.push(args)})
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
assert.deepEqual(await db.searchDestinations(['rtl'],'fifo',()=>true,()=>false),[])
db.delete('RTL-FIFO')
assert.deepEqual(await db.searchDestinations(['rtl'],'writ',()=>true),[])
console.log('Record store: PASS')
