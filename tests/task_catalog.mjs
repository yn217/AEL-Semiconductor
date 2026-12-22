import assert from 'node:assert/strict'
import {taskCatalogPage,taskPageWindow,buildTaskCatalogs} from '../viewer/features/change-review/task-catalog.mjs'

assert.deepEqual(taskPageWindow(0,0),{start:0,end:0,previous:false,next:false})
assert.deepEqual(taskPageWindow(100001,100000),{start:100000,end:100001,previous:true,next:false})
assert.deepEqual(taskPageWindow(21,900),{start:20,end:21,previous:true,next:false})
assert.deepEqual(taskPageWindow(50,23),{start:20,end:40,previous:true,next:true})
assert.throws(()=>taskPageWindow(10,0,0),RangeError)

const items=Array.from({length:100000},(_,i)=>({id:`ART-${i}`,label:`file${i}`,search:`file${i}`}))
const first=await taskCatalogPage(items,'',0,50)
assert.equal(first.rows.length,50)
assert.equal(first.next,50)
const second=await taskCatalogPage(items,'',first.next,50)
assert.equal(second.rows[0].id,'ART-50')
const found=await taskCatalogPage(items,'file99999')
assert.deepEqual(found.rows.map(x=>x.id),['ART-99999'])
assert.equal(found.next,null)
let current=true, yields=0
assert.equal(await taskCatalogPage(items,'missing',0,50,()=>current,async()=>{yields++;current=false}),null)
assert.equal(yields,1)

const records=[
  {kind:'Artifact',id:'R',artifactKind:'rtl',path:'rtl/fifo.sv'},
  {kind:'Artifact',id:'S',artifactKind:'sva',path:'verif/a.sv'},
  {kind:'VerificationPattern',id:'P',title:'Empty',profiles:['default']},
  {kind:'VerificationPattern',id:'OLD',title:'Old',profiles:['default'],lifecycle:'deprecated'},
  {kind:'Trace',id:'T',relation:'implemented_by',from:{id:'Q'},to:{id:'R'}}
]
const catalogs=await buildTaskCatalogs(records,'default')
assert.deepEqual(catalogs.source.rows.map(x=>x.id),['R','S'])
assert.deepEqual(catalogs.verify.rows.map(x=>x.id),['S'])
assert.equal(catalogs.rtl.byId.get('R').label,'rtl/fifo.sv')
assert.deepEqual(catalogs.pattern.rows.map(x=>x.id),['P'])
assert.equal(catalogs.trace.byId.get('T').label,'T · Q → R')
let building=true, slices=0
assert.equal(await buildTaskCatalogs(Array(100000).fill(records[0]),'default',{
  current:()=>building,yieldControl:async()=>{slices++;building=false}
}),null)
assert.equal(slices,1)
