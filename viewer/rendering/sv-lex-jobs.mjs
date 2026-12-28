import {yieldToEventLoop} from '../services/cooperative-yield.mjs'
import {svWindowAnalysis,svLineTokens,unpackSvAnalysis} from './sv-lex.mjs'

// Preserve lexical state across slices when a worker cannot be started.
export async function analyzeSvCooperatively(rows,initial,signal,
  yieldControl=yieldToEventLoop){
  const state={block:!!initial?.block,string:!!initial?.string}, states=[], tokens=[],denseRows=[]
  let size=0
  for(let i=0;i<rows.length;i++){
    signal?.throwIfAborted()
    states.push({...state})
    const row=svLineTokens(rows[i],state,256)
    tokens.push(row);denseRows.push(!!row.dense)
    size+=rows[i].length
    if(size>=32768||i%128===127){size=0;await yieldControl()}
  }
  signal?.throwIfAborted()
  return {states,tokens,denseRows,finalState:{...state}}
}

// Reuse completed workers across dense windows. An active synchronous lexer
// cannot receive cancellation, so superseded jobs must terminate their worker.
export function createSvAnalysisPool(makeWorker,maxIdle=2){
  const idle=[]
  function dispose(){for(const entry of idle){clearTimeout(entry.timer);entry.worker.terminate()}idle.length=0}
  function take(){
    const entry=idle.pop()
    if(!entry)return makeWorker()
    clearTimeout(entry.timer);return entry.worker
  }
  function release(worker){
    if(idle.length>=maxIdle){worker.terminate();return}
    const entry={worker,timer:null}
    entry.timer=setTimeout(()=>{
      const index=idle.indexOf(entry)
      if(index>=0){idle.splice(index,1);worker.terminate()}
    },30000)
    idle.push(entry)
  }
  function prepare(rows,initial,signal){
  if(signal?.aborted)return Promise.reject(new DOMException('Superseded','AbortError'))
  let size=0
  for(const row of rows)size+=row.length
  if(size<32768)return Promise.resolve(svWindowAnalysis(rows,initial))
  return new Promise((resolve,reject)=>{
    let worker,finished=false
    const fallback=()=>{analyzeSvCooperatively(rows,initial,signal).then(resolve,reject)}
    try{worker=take()}catch{fallback();return}
    function finish(reuse){
      if(finished)return false
      finished=true
      signal?.removeEventListener('abort',abort)
      worker.onmessage=worker.onerror=null
      if(reuse)release(worker);else worker.terminate()
      return true
    }
    function abort(){if(finish(false))reject(new DOMException('Superseded','AbortError'))}
    signal?.addEventListener('abort',abort,{once:true})
    worker.onmessage=({data})=>{
      if(!finish(!!(data.packed||data.analysis)))return
      if(data.packed)resolve(unpackSvAnalysis(data.packed))
      else if(data.analysis)resolve(data.analysis)
      else fallback()
    }
    worker.onerror=()=>{if(finish(false))fallback()}
    try{worker.postMessage({rows,initial})}catch{if(finish(false))fallback()}
  })
  }
  return {prepare,dispose}
}

const defaultPool=createSvAnalysisPool(()=>new Worker('/workers/sv-lex-worker.mjs',{type:'module'}))

// Adjacent scrolling windows share most physical lines. Cache lexical results
// by text and incoming lexer state, never by line number alone. A changed
// comment/string state therefore cannot reuse stale highlighting.
export function createSvRowCache(prepareBatch,{maxBytes=4*1024*1024,maxTexts=8192,
  yieldControl=yieldToEventLoop}={}){
  const entries=new Map()
  let bytes=0, newest=null
  const stateKey=s=>Number(!!s?.block)*2+Number(!!s?.string)
  function touch(text,entry){
    if(newest===entry)return
    entries.delete(text);entries.set(text,entry);newest=entry
  }
  function get(text,key){
    const entry=entries.get(text)
    if(!entry)return null
    touch(text,entry)
    return entry.variants.get(key)||null
  }
  function remember(text,key,tokens,next,dense=false){
    if(maxTexts<1||text.length>65536)return {tokens,next,dense}
    let entry=entries.get(text)
    const existing=entry?.variants.get(key)
    // Generated RTL often repeats identical lines within one worker batch.
    // The same text and incoming state have identical lexical results.
    if(existing){touch(text,entry);return existing}
    const packed=ArrayBuffer.isView(tokens)
    const cost=2*text.length+96+(packed?tokens.byteLength:tokens.length*48)
    if(cost>maxBytes)return {tokens,next,dense}
    // Worker rows can be views into one large shared transfer buffer. Copy
    // retained rows so a single cache entry cannot keep that buffer alive.
    const retained=packed?tokens.slice():tokens.map(t=>({...t}))
    if(!entry){entry={variants:new Map(),bytes:0};entries.set(text,entry);bytes+=2*text.length+64;entry.bytes+=2*text.length+64}
    const value={tokens:retained,next:{block:!!next.block,string:!!next.string},dense,cost}
    entry.variants.set(key,value);entry.bytes+=cost;bytes+=cost
    touch(text,entry)
    while(entries.size&&(entries.size>maxTexts||bytes>maxBytes)){
      const oldest=entries.keys().next().value
      bytes-=entries.get(oldest).bytes;entries.delete(oldest)
    }
    return value
  }
  async function prepare(rows,initial={},signal){
    signal?.throwIfAborted()
    const states=[],tokens=[],denseRows=[]
    let state={block:!!initial.block,string:!!initial.string},i=0,work=0
    while(i<rows.length){
      signal?.throwIfAborted()
      const key=stateKey(state),hit=get(rows[i],key)
      if(hit){
        states.push({...state});tokens.push(hit.tokens);denseRows.push(!!hit.dense);state=hit.next;i++
      }else{
        // A text hit alone is insufficient when the incoming lexer state
        // differs. Batch such misses together instead of starting a worker
        // for each line in a changed multiline comment or string.
        let end=i+1, batchChars=rows[i].length
        while(end<rows.length&&end-i<256&&batchChars<262144){
          const hit=entries.get(rows[end])?.variants.get(key)
          if(hit)break
          batchChars+=rows[end].length
          end++
        }
        const analysis=await prepareBatch(rows.slice(i,end),state,signal)
        signal?.throwIfAborted()
        for(let j=0;j<end-i;j++){
          const incoming=analysis.states[j]
          const next=j+1<end-i?analysis.states[j+1]:analysis.finalState||{...incoming}
          // Older/custom batch implementations may omit the outgoing state.
          if(j+1===end-i&&!analysis.finalState)svLineTokens(rows[i+j],next,0)
          const value=remember(rows[i+j],stateKey(incoming),analysis.tokens[j],next,!!analysis.denseRows?.[j])
          states.push({...incoming});tokens.push(value.tokens);denseRows.push(!!value.dense);state=value.next
        }
        i=end
      }
      if(++work>=512){work=0;await yieldControl()}
    }
    return {states,tokens,denseRows}
  }
  return {prepare,clear(){entries.clear();bytes=0;newest=null},get bytes(){return bytes},get size(){return entries.size}}
}

const defaultRows=createSvRowCache((rows,initial,signal)=>defaultPool.prepare(rows,initial,signal))

// Several panes can request the same immutable source window concurrently.
// Each caller may cancel independently; stop the shared job only when all leave.
export function createSharedSvAnalysis(prepare){
  const pending=new WeakMap()
  return function shared(rows,initial={},signal){
    if(signal?.aborted)return Promise.reject(new DOMException('Superseded','AbortError'))
    let jobs=pending.get(rows)
    if(!jobs){jobs=new Map();pending.set(rows,jobs)}
    const key=Number(!!initial.block)*2+Number(!!initial.string)
    let job=jobs.get(key)
    if(!job){
      const controller=new AbortController()
      job={controller,users:0,done:false,promise:null}
      jobs.set(key,job)
      const current=job
      const finish=()=>{current.done=true;if(jobs.get(key)===current)jobs.delete(key)}
      job.promise=Promise.resolve().then(()=>prepare(rows,initial,controller.signal))
      job.promise.then(finish,finish)
    }
    job.users++
    const current=job
    return new Promise((resolve,reject)=>{
      let active=true
      function leave(){
        if(!active)return false
        active=false;signal?.removeEventListener('abort',abort)
        if(--current.users===0&&!current.done){
          if(jobs.get(key)===current)jobs.delete(key)
          current.controller.abort()
        }
        return true
      }
      function abort(){if(leave())reject(new DOMException('Superseded','AbortError'))}
      signal?.addEventListener('abort',abort,{once:true})
      current.promise.then(value=>{if(leave())resolve(value)},error=>{if(leave())reject(error)})
      if(signal?.aborted)abort()
    })
  }
}

const defaultShared=createSharedSvAnalysis((rows,initial,signal)=>defaultRows.prepare(rows,initial,signal))

export function prepareSvAnalysis(rows,initial,signal,makeWorker){
  // An explicitly supplied factory has a private, non-retained worker.
  return makeWorker?createSvAnalysisPool(makeWorker,0).prepare(rows,initial,signal):
    defaultShared(rows,initial,signal)
}
