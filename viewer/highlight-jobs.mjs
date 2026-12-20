import {buildPackedHighlight} from './span-index.js'

// Cooperative fallback for browsers where a Worker cannot be created.
export async function buildHighlightCooperatively(artifact,ranges,packed,signal,
  yieldControl=()=>new Promise(resolve=>setTimeout(resolve,0))){
  const count=packed?packed.spans.length/4:ranges.length, runs=[]
  if(!Number.isInteger(count))throw Error('Invalid coordinates')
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
        if(active.get(pane)?.ticket!==id)return false
        active.delete(pane)
        worker.onmessage=worker.onerror=null
        if(reuse)idle.set(pane,worker)
        else worker.terminate()
        return true
      }
      active.set(pane,{worker,reject,ticket:id,owner,artifact})
      worker.onmessage=({data})=>{
        if(data.ticket!==id||!finish(!data.error))return
        if(data.error)fallback(id)
        else resolve(data.index)
      }
      worker.onerror=()=>{if(finish(false))fallback(id)}
      try {
        if(packed) {
          // Retain the input until completion so a failed worker can be retried.
          const coordinates=Float64Array.from(packed.spans)
          worker.postMessage({ticket:id,artifact,packed:coordinates},[coordinates.buffer])
        } else {
          // Transfer coordinates instead of cloning a tree of span objects.
          const coordinates=new Float64Array(ranges.length*4)
          for(let i=0;i<ranges.length;i++){
            const s=ranges[i].snapshot.span, p=i*4
            coordinates[p]=s.startLine;coordinates[p+1]=s.startColumn
            coordinates[p+2]=s.endLine;coordinates[p+3]=s.endColumn
          }
          worker.postMessage({ticket:id,artifact,packed:coordinates},[coordinates.buffer])
        }
      } catch(error) {if(finish(false))fallback(id)}
    })
  }
  function close() {
    for(const pane of active.keys())cancel(pane)
    for(const worker of idle.values())worker.terminate()
    idle.clear()
  }
  return {get:pane=>active.get(pane),cancel,run,close}
}
