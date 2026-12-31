import assert from 'node:assert/strict'
import {createArtifactCatalog,searchArtifactPage} from '../viewer/services/artifact-catalog.mjs'

let reads=0
let records=Array.from({length:100000},(_,i)=>({
  kind:'Artifact',artifactKind:i%2?'rtl':'spec',id:'A'+i,hash:'hash',path:'p'+i
}))
const catalog=createArtifactCatalog(()=>{reads++;return records})
assert.equal(reads,0)
const files=catalog.list()
assert.equal(files.length,100000)
assert.equal(catalog.get('A99999'),records[99999])
for(let i=0;i<10000;i++)assert.equal(catalog.get('A'+i),records[i])
assert.equal(catalog.list(),files)
records=[{kind:'Artifact',artifactKind:'rtl',id:'NEW',hash:'next'}]
assert.equal(catalog.get('A1'),undefined)
assert.equal(catalog.get('NEW'),records[0])
assert.deepEqual(catalog.list(),records)
records=[...records,{kind:'Artifact',artifactKind:'log',id:'LOG',hash:'log-hash'}]
assert.equal(catalog.get('LOG'),records[1])
assert.deepEqual(catalog.list(),[records[0]])

// Sparse matches must advance even through pages containing no results.
records=Array.from({length:100000},(_,i)=>({
  kind:'Artifact',artifactKind:i===99999?'spec':'rtl',id:'A'+i,
  hash:'hash',path:String(i).padStart(6,'0')+'.sv'
}))
let page=searchArtifactPage(catalog,{kind:'spec',scanLimit:1000})
assert.equal(page.items.length,0)
assert.equal(page.next,1000)
let found=[],cursor=0,pages=0
do{
  page=searchArtifactPage(catalog,{kind:'spec',start:cursor,scanLimit:1000})
  found.push(...page.items);cursor=page.next;pages++
}while(cursor!==null)
assert.equal(pages,100)
assert.deepEqual(found,[records[99999]])
assert.equal(searchArtifactPage(catalog,{query:'a99999',kind:'spec',start:99000}).items[0],records[99999])
assert.throws(()=>searchArtifactPage(catalog,{start:100001}),/cursor/)

// Indexed and sequential paging must retain the same cursor boundaries.
const sequential={list:()=>catalog.list()}
for(const kind of ['rtl','spec','missing',undefined]){
  for(const query of ['', 'A99999', '.sv', 'absent']){
    for(const start of [0,999,98990,99999,100000]){
      const options={kind,query,start,size:3,scanLimit:1000}
      assert.deepEqual(searchArtifactPage(catalog,options),searchArtifactPage(sequential,options))
    }
  }
}
records=[{kind:'Artifact',artifactKind:'spec',id:'A99999',path:'replacement',hash:'new'}]
assert.equal(searchArtifactPage(catalog,{kind:'spec',query:'.sv'}).items.length,0)
assert.equal(searchArtifactPage(catalog,{kind:'spec',query:'replacement'}).items[0],records[0])
