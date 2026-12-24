import {buildPackedHighlight} from './span-index.js'
import {yieldToEventLoop} from '../services/cooperative-yield.mjs'

// Copy coordinates in bounded slices before transferring them to a worker.
// Large selections must remain cancellable even while preparing the message.
export async function packHighlightCooperatively(ranges,packed,signal,
  yieldControl=yieldToEventLoop){
  signal.throwIfAborted()
  const count=packed?packed.spans.length/4:ranges.length
  if(!Number.isInteger(count))throw Error('Invalid coordinates')
  const coordinates=new Float64Array(count*4)
  for(let first=0;first<count;first+=4096){
    signal.throwIfAborted()
    const end=Math.min(count,first+4096)
    if(packed)coordinates.set(packed.spans.subarray?packed.spans.subarray(first*4,end*4):
      packed.spans.slice(first*4,end*4),first*4)
    else for(let i=first;i<end;i++){
      const s=ranges[i].snapshot.span
      coordinates.set([s.startLine,s.startColumn,s.endLine,s.endColumn],i*4)
    }
    if(end<count)await yieldControl()
  }
  signal.throwIfAborted()
  return coordinates
}

// Cooperative fallback for browsers where a Worker cannot be created.
export async function buildHighlightCooperatively(artifact,ranges,packed,signal,
  yieldControl=yieldToEventLoop){
  signal.throwIfAborted()
  const count=packed?packed.spans.length/4:ranges.length, runs=[]
  if(!Number.isInteger(count))throw Error('Invalid coordinates')
  // Ordered disjoint spans already satisfy the worker's index contract.
  // Avoid building and repeatedly merging temporary runs in the fallback.
  let ordered=true, reversed=true, endLine=-1, endColumn=-1, startLineBefore=-1, startColumnBefore=-1
  for(let first=0;first<count&&(ordered||reversed);first+=4096){
    signal.throwIfAborted()
    const end=Math.min(count,first+4096)
    for(let i=first;i<end;i++){
      const at=i*4, s=packed?null:ranges[i].snapshot.span
      const startLine=packed?packed.spans[at]:s.startLine
      const startColumn=packed?packed.spans[at+1]:s.startColumn
      const nextEndLine=packed?packed.spans[at+2]:s.endLine
      const nextEndColumn=packed?packed.spans[at+3]:s.endColumn
      if(startLine<endLine||startLine===endLine&&startColumn<=endColumn)ordered=false
      if(i>0&&(nextEndLine>startLineBefore||
        nextEndLine===startLineBefore&&nextEndColumn>=startColumnBefore))reversed=false
      endLine=packed?packed.spans[at+2]:s.endLine
      endColumn=packed?packed.spans[at+3]:s.endColumn
      startLineBefore=startLine;startColumnBefore=startColumn
      if(!ordered&&!reversed)break
    }
    if(end<count&&(ordered||reversed))await yieldControl()
  }
  if(ordered)return {artifact,packed:await packHighlightCooperatively(ranges,packed,signal,yieldControl)}
  if(reversed){
    // Descending disjoint spans need only a linear reversal. Touching or
    // overlapping spans still go through the merge path below.
    const out=new Float64Array(count*4)
    for(let first=0;first<count;first+=4096){
      signal.throwIfAborted()
      const end=Math.min(count,first+4096)
      for(let i=first;i<end;i++){
        const source=count-1-i, at=i*4
        if(packed){
          for(let k=0;k<4;k++)out[at+k]=packed.spans[source*4+k]
        }else{
          const s=ranges[source].snapshot.span
          out[at]=s.startLine;out[at+1]=s.startColumn;out[at+2]=s.endLine;out[at+3]=s.endColumn
        }
      }
      if(end<count)await yieldControl()
    }
    signal.throwIfAborted()
    return {artifact,packed:out}
  }
  for(let first=0;first<count;first+=4096){
    signal.throwIfAborted()
    const end=Math.min(count,first+4096), data=new Float64Array((end-first)*4)
    if(packed)data.set(packed.spans.subarray?packed.spans.subarray(first*4,end*4):packed.spans.slice(first*4,end*4))
    else for(let i=first;i<end;i++){
      const s=ranges[i].snapshot.span
      data.set([s.startLine,s.startColumn,s.endLine,s.endColumn],(i-first)*4)
    }
    runs.push(buildPackedHighlight(artifact,data).packed)
    await yieldControl()
  }
  async function merge(a,b){
    const out=new Float64Array(a.length+b.length)
    let i=0,j=0,n=0,steps=0
    while(i<a.length||j<b.length){
      signal.throwIfAborted()
      const left=j>=b.length||(i<a.length&&(a[i]<b[j]||(a[i]===b[j]&&a[i+1]<=b[j+1])))
      const src=left?a:b, p=left?i:j
      if(left)i+=4;else j+=4
      const last=n-4
      if(n&&(src[p]<out[last+2]||(src[p]===out[last+2]&&src[p+1]<=out[last+3]))){
        if(src[p+2]>out[last+2]||(src[p+2]===out[last+2]&&src[p+3]>out[last+3])){
          out[last+2]=src[p+2];out[last+3]=src[p+3]
        }
      }else{for(let k=0;k<4;k++)out[n++]=src[p+k]}
      if(++steps%4096===0)await yieldControl()
    }
    return out.slice(0,n)
  }
  while(runs.length>1){
    const next=[]
    for(let i=0;i<runs.length;i+=2)next.push(i+1<runs.length?await merge(runs[i],runs[i+1]):runs[i])
    runs.splice(0,runs.length,...next)
  }
  signal.throwIfAborted()
  return {artifact,packed:runs[0]||new Float64Array()}
}

// Keep completed workers warm. Termination preempts synchronous indexing
// when a newer selection supersedes an in-flight job.
export function createHighlightJobs(makeWorker) {
  const active=new Map(), idle=new Map()
  let ticket=0
  function cancel(pane) {
    const job=active.get(pane)
    if(!job)return
    active.delete(pane)
    job.worker?.terminate()
    job.controller?.abort()
    job.reject(new DOMException('Superseded','AbortError'))
  }
  function run(pane,artifact,ranges,owner,packed=null) {
    cancel(pane)
    return new Promise((resolve,reject)=>{
      function fallback(id){
        const controller=new AbortController()
        active.set(pane,{controller,reject,ticket:id,owner,artifact})
        buildHighlightCooperatively(artifact,ranges,packed,controller.signal).then(value=>{
          if(active.get(pane)?.ticket===id){active.delete(pane);resolve(value)}
        },error=>{if(active.get(pane)?.ticket===id){active.delete(pane);reject(error)}})
      }
      let worker
      try{worker=idle.get(pane)||makeWorker()}catch{
        fallback(++ticket);return
      }
      idle.delete(pane)
      const id=++ticket
      const finish=(reuse)=>{
        if(active.get(pane)?.ticket!==id||active.get(pane)?.worker!==worker)return false
        active.delete(pane)
        controller.abort()
        worker.onmessage=worker.onerror=null
        if(reuse)idle.set(pane,worker)
        else worker.terminate()
        return true
      }
      const controller=new AbortController()
      active.set(pane,{worker,controller,reject,ticket:id,owner,artifact})
      worker.onmessage=({data})=>{
        if(data.ticket!==id||!finish(!data.error))return
        if(data.error)fallback(id)
        else resolve(data.index)
      }
      worker.onerror=()=>{if(finish(false))fallback(id)}
      function send(coordinates){
        if(active.get(pane)?.ticket!==id)return
        try{worker.postMessage({ticket:id,artifact,packed:coordinates},[coordinates.buffer])}
        catch{if(finish(false))fallback(id)}
      }
      const count=packed?packed.spans.length/4:ranges.length
      if(count>4096){
        packHighlightCooperatively(ranges,packed,controller.signal).then(send,error=>{
          if(finish(false))reject(error)
        })
      }else try{
        if(!Number.isInteger(count))throw Error('Invalid coordinates')
        const coordinates=new Float64Array(count*4)
        if(packed)coordinates.set(packed.spans)
        else for(let i=0;i<count;i++){
          const s=ranges[i].snapshot.span
          coordinates.set([s.startLine,s.startColumn,s.endLine,s.endColumn],i*4)
        }
        send(coordinates)
      }catch{if(finish(false))fallback(id)}
    })
  }
  function close() {
    for(const pane of active.keys())cancel(pane)
    for(const worker of idle.values())worker.terminate()
    idle.clear()
  }
  return {get:pane=>active.get(pane),cancel,run,close}
}
