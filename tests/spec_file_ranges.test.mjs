import assert from 'node:assert/strict'
import {specFileJump,specRangeNeighbor} from '../viewer/features/spec-rtl/spec-files.mjs'

const files=[{id:'F1',path:'a.md',count:51},{id:'F2',path:'b.md',count:2}]
const anchor=(file,index)=>({id:file+'-'+index,artifact:file,valid:true,
  snapshot:{span:{startLine:index*3+1,startColumn:2,endLine:index*3+1,endColumn:5}}})
const calls=[]
const access={files:async(index,query)=>{calls.push(['file',index,query]);return files[index]},
  locations:async(file,index)=>{calls.push(['range',file,index]);return anchor(file,index)}}
const cursor={file:files[0],fileIndex:0,fileTotal:2,rangeIndex:49,rangeTotal:51,query:'spec'}
let next=await specRangeNeighbor(cursor,1,access)
assert.equal(next.rangeIndex,50)
next=await specRangeNeighbor(next,1,access)
assert.equal(next.file.id,'F2');assert.equal(next.rangeIndex,0)
assert.deepEqual(calls,[['range','F1',50],['file',1,'spec'],['range','F2',0]])
const prior=await specRangeNeighbor(next,-1,access)
assert.equal(prior.file.id,'F1');assert.equal(prior.rangeIndex,50)
assert.equal(await specRangeNeighbor({...cursor,fileIndex:0,rangeIndex:0},-1,access),null)
assert.equal(specFileJump(files[0],anchor('F2',0)),null)
assert.equal(specFileJump(files[0],{...anchor('F1',0),valid:false}),null)
assert.equal(await specRangeNeighbor(cursor,1,{...access,locations:async()=>anchor('F2',50)}),null)
console.log('Specification range navigation: PASS')
