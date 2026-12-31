import assert from 'node:assert/strict'
import {createRangeReader,mapConcurrent,readRangePreview} from '../viewer/services/range-reader.mjs'
import {request} from '../viewer/services/connection.mjs'
let active=0, peak=0
const calls=[]
globalThis.fetch=async (url,{signal})=>{
  calls.push(url)
  active++
  peak=Math.max(peak,active)
  await new Promise(resolve=>setTimeout(resolve,2))
  active--
  if(signal.aborted)throw new DOMException('Aborted','AbortError')
  return {ok:true,json:async()=>({text:url})}
}
const controller=new AbortController()
const read=createRangeReader(controller.signal)
const file={id:'ART',hash:'abc',lines:100}
const spans=Array.from({length:30},(_,i)=>({startLine:i+1,startColumn:1,endLine:i+1,endColumn:2}))
const values=await mapConcurrent([...spans,spans[0]],4,span=>read(file,span,192))
assert.equal(calls.length,30)
assert.equal(values[0],values.at(-1))
assert.ok(peak<=4)
// A failed read must stop dispatching the rest of a large review batch.
const dispatched=[]
let release
const gate=new Promise(resolve=>{release=resolve})
const batch=mapConcurrent(Array.from({length:1000},(_,i)=>i),2,async index=>{
  dispatched.push(index)
  if(index===0){await gate;return index}
  throw Error('snapshot changed')
})
await assert.rejects(batch,/snapshot changed/)
release()
await new Promise(resolve=>setTimeout(resolve,0))
assert.deepEqual(dispatched,[0,1])
await assert.rejects(mapConcurrent([1],0,async x=>x),RangeError)
// Repeatedly viewed source ranges stay cached across a full cache turnover.
const cachedRead=createRangeReader(new AbortController().signal)
const many=Array.from({length:130},(_,i)=>({startLine:i+1,startColumn:1,endLine:i+1,endColumn:2}))
const largeFile={...file,lines:200}
for(const span of many.slice(0,128))await cachedRead(largeFile,span,192)
await cachedRead(largeFile,many[0],192)
await cachedRead(largeFile,many[128],192)
const beforeHot=calls.length
await cachedRead(largeFile,many[0],192)
assert.equal(calls.length,beforeHot,'recently viewed range must not be evicted')
await cachedRead(largeFile,many[1],192)
assert.equal(calls.length,beforeHot+1,'least recently used range should be evicted')
// Byte pressure evicts old payloads even below the entry limit.
const byteRead=createRangeReader(new AbortController().signal,{maxEntries:10,maxBytes:100})
await byteRead(largeFile,many[0],192)
await byteRead(largeFile,many[1],192)
const beforeByteRetry=calls.length
await byteRead(largeFile,many[0],192)
assert.equal(calls.length,beforeByteRetry+1)
assert.throws(()=>createRangeReader(undefined,{maxBytes:-1}),RangeError)
controller.abort()
await assert.rejects(read(file,spans[0],192),error=>error.name==='AbortError')
await assert.rejects(read(file,{startLine:99,startColumn:1,endLine:99,endColumn:2},192))
await assert.rejects(read(file,{startLine:0,startColumn:1,endLine:1,endColumn:2},192))
const long={startLine:2,startColumn:3,endLine:250,endColumn:4}
const previewController=new AbortController()
await assert.rejects(readRangePreview(async()=>{
  previewController.abort()
  return 'obsolete'
},file,spans[0],192,previewController.signal),error=>error.name==='AbortError')
let requested
const preview=await readRangePreview(async(_file,span)=>{requested=span;return 'prefix'},file,long,192)
assert.deepEqual(requested,{startLine:2,startColumn:3,endLine:18,endColumn:1})
assert.deepEqual(preview,{text:'prefix',truncated:true})
assert.equal(long.endLine,250)
const unavailable=await readRangePreview(async()=>{throw Object.assign(Error('oversized'),{status:400})},file,long,192)
assert.deepEqual(unavailable,{text:null,truncated:true})
const longFirstLine=await readRangePreview(async(_file,span)=>{
  if(span.endLine!==span.startLine)throw Object.assign(Error('too large'),{status:400})
  return 'x'.repeat(span.endColumn-span.startColumn)
},file,long,192)
assert.equal(longFirstLine.truncated,true)
assert.equal(longFirstLine.text.length,16384)
const wide={startLine:4,startColumn:9,endLine:4,endColumn:100000}
const wideReads=[]
const widePreview=await readRangePreview(async(_file,span)=>{
  wideReads.push(span)
  if(span.endColumn-span.startColumn>16384)throw Object.assign(Error('oversized'),{status:400})
  return 'bounded prefix'
},file,wide,192)
assert.deepEqual(widePreview,{text:'bounded prefix',truncated:true})
assert.equal(wideReads[1].endColumn,16393)
assert.equal(wide.endColumn,100000)
await assert.rejects(readRangePreview(async(_file,span)=>{
  if(span.endColumn===wide.endColumn)throw Object.assign(Error('oversized'),{status:400})
  throw Object.assign(Error('conflict'),{status:409})
},file,wide,192),error=>error.status===409)
await assert.rejects(readRangePreview(async()=>{throw new DOMException('Aborted','AbortError')},
  file,long,192))
assert.deepEqual(await readRangePreview(async()=>{throw Object.assign(Error('missing'),{status:404})},file,long,192),{text:null,truncated:true})
await assert.rejects(readRangePreview(async()=>{throw Object.assign(Error('conflict'),{status:409})},
  file,long,192),/conflict/)
await assert.rejects(readRangePreview(async()=>{throw Error('offline')},file,long,192),/offline/)
await assert.rejects(readRangePreview(async()=>{throw Object.assign(Error('server'),{status:503})},
  file,long,192),/server/)
let conflicts=0
globalThis.fetch=async()=>{conflicts++;return {ok:false,status:409}}
const stale= createRangeReader(new AbortController().signal)
await assert.rejects(readRangePreview(stale,file,{startLine:1,startColumn:1,endLine:2,endColumn:2},192),
  error=>error.status===409&&error.message.includes('版'))
assert.equal(conflicts,1)
// Bound dispatch even when callers request many ranges at once. Cancellation
// rejects queued work without sending it to Core.
const queuedController=new AbortController(), dispatchedRanges=[]
globalThis.fetch=(url,{signal})=>new Promise((resolve,reject)=>{
  dispatchedRanges.push(url)
  signal.addEventListener('abort',()=>reject(signal.reason),{once:true})
})
const queuedRead=createRangeReader(queuedController.signal,{maxConcurrent:2})
const queuedResults=spans.slice(0,6).map(span=>queuedRead(file,span,192))
const settled=Promise.allSettled(queuedResults)
await new Promise(resolve=>setTimeout(resolve,0))
assert.equal(dispatchedRanges.length,2)
queuedController.abort()
assert.ok((await settled).every(result=>result.status==='rejected'))
assert.equal(dispatchedRanges.length,2)
assert.throws(()=>createRangeReader(undefined,{maxConcurrent:0}),RangeError)
// A foreground selection promotes an already queued background range.
const priorityCalls=[]
globalThis.fetch=url=>new Promise(resolve=>priorityCalls.push({url,resolve}))
const priorityRead=createRangeReader(new AbortController().signal,{maxConcurrent:1})
const busy=priorityRead(file,spans[0],192)
const background=priorityRead(file,spans[1],192,{background:true})
const promoted=priorityRead(file,spans[2],192,{background:true})
const selected=priorityRead(file,spans[2],192)
await new Promise(resolve=>setTimeout(resolve,0))
assert.equal(priorityCalls.length,1)
priorityCalls[0].resolve({ok:true,json:async()=>({text:'busy'})})
await busy
await new Promise(resolve=>setTimeout(resolve,0))
assert.equal(priorityCalls[1].url.split('/').slice(-4).join('/'),
  [spans[2].startLine,spans[2].startColumn,spans[2].endLine,spans[2].endColumn].join('/'))
priorityCalls[1].resolve({ok:true,json:async()=>({text:'selected'})})
assert.deepEqual(await Promise.all([promoted,selected]),['selected','selected'])
await new Promise(resolve=>setTimeout(resolve,0))
priorityCalls[2].resolve({ok:true,json:async()=>({text:'background'})})
assert.equal(await background,'background')
// Foreground navigation can displace queued prefetch at the pending limit.
const pressureCalls=[]
globalThis.fetch=url=>new Promise(resolve=>pressureCalls.push({url,resolve}))
const pressureRead=createRangeReader(new AbortController().signal,{maxConcurrent:1,maxPending:2})
const running=pressureRead(file,spans[0],192)
const discarded=pressureRead(file,spans[1],192,{background:true})
const discardedCheck=assert.rejects(discarded,{name:'AbortError'})
const foregroundRead=pressureRead(file,spans[2],192)
await discardedCheck
await new Promise(resolve=>setTimeout(resolve,0))
pressureCalls[0].resolve({ok:true,json:async()=>({text:'running'})})
await running
await new Promise(resolve=>setTimeout(resolve,0))
assert.equal(pressureCalls.length,2)
assert.ok(pressureCalls[1].url.endsWith('/3/1/3/2'))
pressureCalls[1].resolve({ok:true,json:async()=>({text:'foreground'})})
assert.equal(await foregroundRead,'foreground')
// A previously cached source range cannot be read after session revocation.
globalThis.fetch=async url=>url==='/expired'?{status:401}:{ok:true,json:async()=>({text:'source'})}
const protectedRead=createRangeReader(new AbortController().signal)
assert.equal(await protectedRead(file,spans[0],192),'source')
await assert.rejects(request('/expired'),{name:'AbortError'})
await assert.rejects(protectedRead(file,spans[0],192),{name:'AbortError'})
console.log('Range reader: PASS')
