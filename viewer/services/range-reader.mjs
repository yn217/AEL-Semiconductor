import {request as fetch,readPermissionSignal} from './connection.mjs'

// Bound concurrent requests while retaining the input order.
export async function mapConcurrent(items, limit, fn) {
  if(!Number.isSafeInteger(limit)||limit<1)throw new RangeError('Concurrency must be a positive integer')
  const result=new Array(items.length)
  let next=0, failed=false
  async function worker(){
    while(!failed&&next<items.length){
      const index=next++
      try{result[index]=await fn(items[index],index)}
      catch(error){failed=true;throw error}
    }
  }
  await Promise.all(Array.from({length:Math.min(limit,items.length)},worker))
  return result
}

export function createRangeReader(signal, {maxEntries=128,maxBytes=8*1024*1024,maxPending=128,maxConcurrent=8}={}) {
  signal=signal?AbortSignal.any([signal,readPermissionSignal()]):readPermissionSignal()
  if(!Number.isSafeInteger(maxEntries)||maxEntries<0||!Number.isSafeInteger(maxBytes)||maxBytes<0||
     !Number.isSafeInteger(maxPending)||maxPending<1||!Number.isSafeInteger(maxConcurrent)||maxConcurrent<1)
    throw new RangeError('Invalid range cache limits')
  const pending=new Map()
  const cache=new Map()
  const waiting=[]
  let active=0
  let foregroundStreak=0
  function pump(){
    while(active<maxConcurrent&&waiting.length&&!signal?.aborted){
      // Serve interactive reads first, while allowing queued background work
      // to progress during sustained navigation.
      const background=waiting.findIndex(job=>job.background)
      const foreground=waiting.findIndex(job=>!job.background)
      // Keep one transport slot available for a new interactive selection.
      // With a single slot, background work may start only while idle.
      const backgroundAllowed=maxConcurrent===1?active===0:active<maxConcurrent-1
      const index=background>=0&&backgroundAllowed&&(foreground<0||foregroundStreak>=3)?background:foreground
      if(index<0)break
      const [job]=waiting.splice(index,1)
      foregroundStreak=job.background?0:foregroundStreak+1
      active++
      Promise.resolve().then(job.run).then(job.resolve,job.reject).finally(()=>{
        active--;pump()
      })
    }
  }
  signal?.addEventListener('abort',()=>{
    cache.clear();bytes=0
    for(const job of waiting.splice(0))job.reject(signal.reason)
  },{once:true})
  function schedule(run,background){
    const job={run,background}
    const promise=new Promise((resolve,reject)=>{
      if(signal?.aborted){reject(signal.reason);return}
      Object.assign(job,{resolve,reject});waiting.push(job);pump()
    })
    return {promise,promote:()=>{job.background=false;pump()},cancelBackground:()=>{
      const index=waiting.indexOf(job)
      if(!job.background||index<0)return false
      waiting.splice(index,1)
      job.reject(new DOMException('Background read superseded','AbortError'))
      return true
    }}
  }
  let bytes=0
  function remember(key,text){
    // Account for UTF-16 payload and keys. Oversized entries remain readable
    // without displacing the working set.
    if(typeof text!=='string')return
    const size=2*(key.length+text.length)
    if(!maxEntries||size>maxBytes)return
    while(cache.size&&(cache.size>=maxEntries||bytes+size>maxBytes)){
      const oldest=cache.keys().next().value
      bytes-=cache.get(oldest).size
      cache.delete(oldest)
    }
    cache.set(key,{text,size});bytes+=size
  }
  function read(file,span,page,{background=false}={}){
    if(signal?.aborted)return Promise.reject(signal.reason)
    const {startLine:lo,startColumn:a,endLine:hi,endColumn:b}=span
    if(!file||lo<1||hi<lo||hi>file.lines||hi-lo>=page||a<1||b<1||(lo===hi&&a>=b))
      return Promise.reject(Error('行・列の範囲を確認してください。'))
    const key=[file.id,file.hash,lo,a,hi,b].join('/')
    if(cache.has(key)){
      const cached=cache.get(key)
      cache.delete(key);cache.set(key,cached)
      return Promise.resolve(cached.text)
    }
    if(!pending.has(key)){
      if(pending.size>=maxPending){
        // A background prefetch must not occupy every slot when the user
        // selects a new source. Cancel only work that has not been dispatched.
        if(!background)for(const [oldKey,task] of pending){
          if(task.cancelBackground()){pending.delete(oldKey);break}
        }
        if(pending.size>=maxPending)return Promise.reject(Error('原文取得の待機上限に達しました。'))
      }
      const task=schedule(async()=>{
        signal?.throwIfAborted()
        const response=await fetch('/api/range/'+key,{signal})
        if(!response.ok){
          const error=Error(response.status===409?'原文の版が変わりました。最新版を読み込んでください。':
            '原文の範囲を確認してください。')
          error.status=response.status
          throw error
        }
        const data=await response.json()
        signal?.throwIfAborted()
        remember(key,data.text)
        return data.text
      },background)
      pending.set(key,task)
      const release=()=>{if(pending.get(key)===task)pending.delete(key)}
      task.promise.then(release,release)
    }
    const task=pending.get(key)
    if(!background)task.promote()
    return task.promise
  }
  return function measuredRead(file,span,page,options={}){
    // Measuring is opt-in. Include queue wait and cache hits, while keeping
    // background prefetch separate from user-facing evidence latency.
    if(!globalThis.document?.documentElement?.hasAttribute('data-render-metrics'))return read(file,span,page,options)
    const start=performance.now(),operation=options.background?'source-prefetch':'source-range'
    const report=outcome=>window.dispatchEvent(new CustomEvent('sael:operation-timing',{
      detail:{operation,phase:'response',outcome,ms:performance.now()-start}}))
    return read(file,span,page,options).then(value=>{report('completed');return value},error=>{
      report(error?.name==='AbortError'?'cancelled':'failed');throw error
    })
  }
}

// Preview large anchors without treating an excerpt as the complete source
// used for anchor hashing. Keep the original span for navigation and review.
export async function readRangePreview(read,file,span,page,signal) {
  const readChecked=async range=>{
    signal?.throwIfAborted()
    const text=await read(file,range,page,{background:true})
    signal?.throwIfAborted()
    return text
  }
  try {
    if(span.endLine-span.startLine>=page)throw Object.assign(Error('Range exceeds page'),{status:400})
    const text=await readChecked(span)
    return {text,truncated:false}
  } catch(error) {
    if(signal?.aborted||error.name==='AbortError')throw error
    if(error.status===404)return {text:null,truncated:true}
    if(error.status!==400)throw error
    if(span.endLine===span.startLine){
      // Columns count Unicode code points. Four UTF-8 bytes per code point
      // keeps this prefix within the Core's 64 KiB response limit.
      let length=Math.min(16384,span.endColumn-span.startColumn-1)
      while(length>0){
        signal?.throwIfAborted()
        const prefix={...span,endColumn:span.startColumn+length}
        try{return {text:await readChecked(prefix),truncated:true}}
        catch(prefixError){
          if(signal?.aborted||prefixError.name==='AbortError'||![400,404].includes(prefixError.status))throw prefixError
          length=Math.floor(length/2)
        }
      }
    }
    if(span.endLine>span.startLine) {
      const lines=Math.min(16,page-1,span.endLine-span.startLine)
      for(const count of new Set([lines,1])){
        if(count<1)continue
        const prefix={startLine:span.startLine,startColumn:span.startColumn,
          endLine:span.startLine+count,endColumn:1}
        try{return {text:await readChecked(prefix),truncated:true}}
        catch(prefixError){
          if(signal?.aborted||prefixError.name==='AbortError'||![400,404].includes(prefixError.status))throw prefixError
        }
      }
      // A single very long first line can exceed the byte limit even for a
      // one-line prefix. Recover a bounded column excerpt for navigation.
      for(let length=16384;length>=1;length=Math.floor(length/2)){
        signal?.throwIfAborted()
        const prefix={startLine:span.startLine,startColumn:span.startColumn,
          endLine:span.startLine,endColumn:span.startColumn+length}
        try{return {text:await readChecked(prefix),truncated:true}}
        catch(prefixError){
          if(signal?.aborted||prefixError.name==='AbortError'||![400,404].includes(prefixError.status))throw prefixError
        }
      }
    }
    return {text:null,truncated:true}
  }
}
