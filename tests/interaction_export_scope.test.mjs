import assert from 'node:assert/strict'
import {interactionExportScope,streamInteractionExport} from '../viewer/features/operation-combination/interaction-preview.mjs'

assert.deepEqual(interactionExportScope({pair:['READ','WRITE'],kind:'before'}).params,
  {left:'READ',right:'WRITE',relation:'before'})
assert.deepEqual(interactionExportScope({multiOps:['READ','WRITE','RESET']}).params,
  {multi:'1',ops:'READ,WRITE,RESET'})
assert.deepEqual(interactionExportScope({multiOps:[]}).params,{multi:'1'})
assert.deepEqual(interactionExportScope({}).params,{})
const scope=interactionExportScope({pair:['READ','WRITE'],kind:'before'})
let output=''
const result=await streamInteractionExport(async(start,size,gaps)=>{
  assert.deepEqual(scope.params,{left:'READ',right:'WRITE',relation:'before'})
  assert.equal(start,0);assert.equal(gaps,true)
  return {total:1,next:null,cases:[{id:'C1',title:'selected pair',gaps:['missing']}]}
},chunk=>{output+=chunk},'json',true,new AbortController().signal,()=>{},false,scope.params)
assert.equal(result.count,1)
assert.equal(JSON.parse(output).cases[0].id,'C1')
assert.deepEqual(JSON.parse(output).scope,scope.params)
console.log('Interaction export scope: PASS')
