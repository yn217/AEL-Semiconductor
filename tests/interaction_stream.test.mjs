import test from 'node:test'
import assert from 'node:assert/strict'
import {streamInteractionExport} from '../viewer/features/operation-combination/interaction-preview.mjs'

test('stream all filtered pages with bounded writes',async()=>{
  const total=2505,chunks=[],starts=[]
  const fetchPage=async(start,size,gaps)=>{
    assert.equal(gaps,true);starts.push(start)
    const end=Math.min(total,start+size)
    return {total,next:end<total?end:null,cases:Array.from({length:end-start},(_,i)=>
      ({id:'C'+(start+i),title:'=test',gaps:['missing']}))}
  }
  const signal=new AbortController().signal
  const result=await streamInteractionExport(fetchPage,async chunk=>{chunks.push(chunk)},'json',true,signal)
  assert.deepEqual(result,{count:total,total});assert.equal(starts.length,26)
  const json=JSON.parse(chunks.join(''))
  assert.equal(json.count,total);assert.equal(json.cases.at(-1).id,'C2504')
  assert.equal(json.verified,false);assert.equal(json.truncated,false)
  chunks.length=0
  await streamInteractionExport(fetchPage,async chunk=>{chunks.push(chunk)},'csv',true,signal)
  assert.match(chunks.join(''),/C0,'=test,missing/)
})

test('cancelled and invalid pages fail before completing output',async()=>{
  const controller=new AbortController()
  await assert.rejects(streamInteractionExport(async()=>({total:1,next:null,cases:[{id:'C'}]}),
    async()=>controller.abort(),'csv',false,controller.signal),/中止/)
  await assert.rejects(streamInteractionExport(async()=>({total:2,next:0,cases:[]}),
    async()=>{},'json',false,new AbortController().signal),/無効/)
})
