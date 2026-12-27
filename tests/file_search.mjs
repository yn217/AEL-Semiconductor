import assert from 'node:assert/strict'
import {fileCatalog,scopedFileCatalog,searchFiles} from '../viewer/features/spec-rtl/file-search.mjs'

// Extending a dense query only revisits its matches, even above the position
// array limit. Non-matching catalog entries must not be searched again.
{
  let reads=0
  const hit={id:'H',get text(){reads++;return 'alpha beta'}}
  const miss={id:'M',get text(){reads++;return 'other'}}
  const catalog=Array.from({length:400002},(_,i)=>i%2?miss:hit), cache={}
  assert.equal((await searchFiles(catalog,'alpha',()=>true,async()=>{},cache)).total,200001)
  assert.equal(cache.positions,null)
  reads=0
  assert.equal((await searchFiles(catalog,'alpha beta',()=>true,async()=>{},cache)).total,200001)
  assert.equal(reads,200001)
  assert.deepEqual((await searchFiles(catalog,'alpha beta',()=>true,async()=>{},cache,200000)).ids,['H'])
}

// Search accepts width variants while preserving the artifact's original ID.
const widthCatalog=fileCatalog([{kind:'Artifact',artifactKind:'spec',id:'ART-WIDTH',
  path:'仕様/ＦＩＦＯ_ｶﾞｲﾄﾞ.md'}])
assert.deepEqual(await searchFiles(widthCatalog,'fifo_ガイド'),{ids:['ART-WIDTH'],total:1})
assert.deepEqual(await searchFiles(widthCatalog,'ＦＩＦＯ'),{ids:['ART-WIDTH'],total:1})

const records=Array.from({length:100000},(_,i)=>({
  kind:'Artifact',artifactKind:i%2?'rtl':'spec',id:'ART-'+i,path:'src/日本語/'+i+'.sv'
}))
records.push({kind:'Artifact',artifactKind:'diagram',id:'DIAGRAM',path:'diagram.svg'})
const catalog=fileCatalog(records)
assert.equal(catalog.length,100000)
const allArtifacts=fileCatalog([{kind:'Artifact',artifactKind:'log',id:'LOG-1',path:'run.log',hash:'abc'},
  {kind:'Artifact',artifactKind:'rtl',id:'MISSING',path:'missing.sv'}],true)
assert.deepEqual(allArtifacts.map(f=>f.id),['LOG-1'])
const comparisonLogs=fileCatalog([
  {kind:'Artifact',artifactKind:'log',id:'LOG-1',path:'run.LOG'},
  {kind:'Artifact',artifactKind:'log',id:'LOG-2',path:'wave.vcd'},
  {kind:'Requirement',artifactKind:'log',id:'NOT-ART',path:'other.log'}])
assert.deepEqual(await searchFiles(comparisonLogs,'run.log'),{ids:['LOG-1'],total:1})
const scoped=fileCatalog([
  {kind:'Artifact',artifactKind:'rtl',id:'RTL-1',path:'fifo.sv'},
  {kind:'Artifact',artifactKind:'log',id:'LOG-1',path:'fifo.log'},
  {kind:'Artifact',artifactKind:'sva',id:'SVA-1',path:'fifo_sva.sv'}])
assert.deepEqual(await searchFiles(scopedFileCatalog(scoped,['log']),'fifo'),{ids:['LOG-1'],total:1})
assert.deepEqual(await searchFiles(scopedFileCatalog(scoped,['rtl','sva']),''),
  {ids:['RTL-1','SVA-1'],total:2})
assert.equal(scopedFileCatalog(scoped,null),scoped)
const all=await searchFiles(catalog,'')
assert.equal(all.total,100000)
assert.equal(all.ids.length,100)
const match=await searchFiles(catalog,'ART-99999',()=>true,async()=>{})
assert.deepEqual(match,{ids:['ART-99999'],total:1})
const many=await searchFiles(catalog,'日本語',()=>true,async()=>{})
assert.equal(many.total,100000)
assert.equal(many.ids.length,100)
const second=await searchFiles(catalog,'日本語',()=>true,async()=>{},null,100)
assert.equal(second.total,100000)
assert.deepEqual(second.ids,catalog.slice(100,200).map(r=>r.id))
const last=await searchFiles(catalog,'',()=>true,async()=>{},null,99950)
assert.deepEqual(last.ids,catalog.slice(99950).map(r=>r.id))
assert.equal(last.total,100000)
assert.deepEqual((await searchFiles(catalog,'日本語',()=>true,async()=>{},null,100000)).ids,[])
await assert.rejects(()=>searchFiles(catalog,'',()=>true,async()=>{},null,-1))
let current=true, yields=0
const canceled=await searchFiles(catalog,'src',()=>current,async()=>{yields++;current=false})
assert.equal(canceled,null)
assert.equal(yields,1)
let reads=0
const small=['alpha','alphabet','beta'].map((text,i)=>({id:String(i),get text(){reads++;return text}}))
const cache={}
await searchFiles(small,'alpha',()=>true,async()=>{},cache)
reads=0
assert.deepEqual(await searchFiles(small,'alphabet',()=>true,async()=>{},cache),{ids:['1'],total:1})
assert.equal(reads,2)
await searchFiles(small,'beta',()=>true,async()=>{},cache)
assert.equal(cache.query,'beta')
reads=0
assert.deepEqual(await searchFiles(small,'beta',()=>true,async()=>{},cache),{ids:['2'],total:1})
assert.equal(reads,0)
// A superseded empty query must leave the newer query's cache intact.
const savedPositions=cache.positions
assert.equal(await searchFiles(small,'',()=>false,async()=>{},cache),null)
assert.equal(cache.query,'beta')
assert.equal(cache.positions,savedPositions)
assert.deepEqual(await searchFiles(small,'beta',()=>true,async()=>{},cache),{ids:['2'],total:1})

let largeReads=0
const large=Array.from({length:420002},(_,i)=>({
  id:String(i),get text(){largeReads++;return i%2?'match':'other'}
}))
const largeCache={}
const initial=await searchFiles(large,'match',()=>true,async()=>{},largeCache)
assert.equal(initial.total,210001)
assert.equal(largeCache.positions,null)
largeReads=0
const page=await searchFiles(large,'match',()=>true,async()=>{},largeCache,200000)
assert.deepEqual(page.ids,Array.from({length:100},(_,i)=>String((200000+i)*2+1)))
assert.equal(page.total,210001)
assert.ok(largeReads<1000,largeReads)
largeReads=0
assert.deepEqual(await searchFiles(large,'match',()=>true,async()=>{},largeCache,210001),
  {ids:[],total:210001})
assert.equal(largeReads,0)

// The final page of a catalog larger than the old checkpoint coverage must
// resume near the end, even if all entries match.
let denseReads=0
const dense=Array(2700000).fill({id:'FILE',get text(){denseReads++;return 'match'}})
const denseCache={}
await searchFiles(dense,'match',()=>true,async()=>{},denseCache)
assert.ok(denseCache.checkpoints.size<=256)
denseReads=0
const tail=await searchFiles(dense,'match',()=>true,async()=>{},denseCache,2699950)
assert.equal(tail.total,2700000)
assert.equal(tail.ids.length,50)
assert.ok(denseReads<11000,denseReads)
console.log('100,000-file search and cancellation: PASS')
