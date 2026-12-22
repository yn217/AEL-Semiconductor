import assert from 'node:assert/strict'
import {createArtifactCatalog} from '../viewer/artifact-catalog.mjs'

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
