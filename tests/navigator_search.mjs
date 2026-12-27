import assert from 'node:assert/strict'
import {buildNavigatorCatalog,navigatorPage} from '../viewer/services/navigator-search.mjs'

// Paging a filtered large catalog must not recheck every row's text.
{
  let reads=0
  const rows=Array.from({length:100000},(_,i)=>({id:'R'+i,
    get text(){reads++;return i%2?'other':'needle'}}))
  const data={catalog:new Map([['spec',rows]])}
  const first=await navigatorPage(data,{tab:'spec',term:'needle'})
  assert.equal(first.total,50000)
  reads=0
  const next=await navigatorPage(data,{tab:'spec',term:'needle',start:60})
  assert.equal(next.items[0].id,'R120')
  assert.equal(next.total,50000)
  assert.equal(reads,0)
  assert.equal(await navigatorPage(data,{tab:'spec',term:'needle'},()=>false),null)
}

// Extending a cached query should inspect only its complete match set.
{
  let reads=0
  const rows=Array.from({length:100000},(_,i)=>({id:'R'+i,
    get text(){reads++;return i%4===0?'needle alpha':i%2===0?'needle beta':'other'}}))
  const data={catalog:new Map([['spec',rows]])}
  assert.equal((await navigatorPage(data,{tab:'spec',term:'needle'})).total,50000)
  reads=0
  const narrowed=await navigatorPage(data,{tab:'spec',term:'needle alpha',start:60})
  assert.equal(narrowed.total,25000)
  assert.equal(narrowed.items[0].id,'R240')
  assert.equal(reads,50000)
}

const records=[
  {id:'R-0',kind:'Requirement',title:'FIFO'},
  {id:'R-1',kind:'Requirement',parent:'R-0',title:'Write'},
  {id:'R-2',kind:'Requirement',parent:'R-1',title:'Full'},
  {id:'C-0',kind:'Component',title:'Core'},
  {id:'A-0',kind:'Artifact',path:'rtl/fifo.sv'},
  {id:'V-0',kind:'VerificationPattern',title:'Full check'}
]
const data=await buildNavigatorCatalog(records)
const page=options=>navigatorPage(data,options)
assert.deepEqual((await page({tab:'spec',collapsed:['R-0']})).items.map(r=>r.id),['R-0'])
assert.deepEqual((await page({tab:'spec',term:'full',collapsed:['R-0']})).items.map(r=>r.id),['R-2'])
const revealed=await page({tab:'spec',collapsed:['R-0','R-1'],reveal:'R-2'})
assert.deepEqual(revealed.expanded,['R-1','R-0'])
assert.equal(revealed.total,3)
assert.equal((await page({tab:'bookmarks',bookmarks:['missing','A-0']})).items[0].id,'A-0')
assert.equal((await page({tab:'files',term:'fifo.sv'})).total,1)
assert.equal((await page({tab:'verification'})).total,1)
const large=await buildNavigatorCatalog(Array.from({length:10000},(_,i)=>({
  id:'R-'+String(i).padStart(5,'0'),kind:'Requirement',title:'Requirement '+i
})))
const last=await navigatorPage(large,{tab:'spec',reveal:'R-09999'})
assert.equal(last.start,9960)
assert.equal(last.items.at(-1).id,'R-09999')
assert.equal(await navigatorPage(large,{tab:'spec'},()=>false,async()=>{}),null)
const cyclic=await buildNavigatorCatalog([
  {id:'A',kind:'Requirement',parent:'B'},
  {id:'B',kind:'Requirement',parent:'A'}
])
assert.equal((await navigatorPage(cyclic,{tab:'spec'})).total,2)
let current=true, yields=0
assert.equal(await buildNavigatorCatalog(Array(10000).fill(records[0]),{
  current:()=>current,yieldControl:async()=>{yields++;current=false}
}),null)
assert.equal(yields,1)
const shuffled=Array.from({length:5000},(_,i)=>({id:'R-'+String(4999-i).padStart(4,'0'),kind:'Requirement'}))
const sorted=await buildNavigatorCatalog(shuffled,{yieldControl:async()=>{}})
assert.equal(sorted.catalog.get('spec')[0].id,'R-0000')
assert.equal(sorted.positions.get('spec').get('R-4999'),4999)
console.log('navigator search OK')
