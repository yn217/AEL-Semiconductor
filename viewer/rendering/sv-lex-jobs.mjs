import {yieldToEventLoop} from '../services/cooperative-yield.mjs'
import {svWindowAnalysis,svLineTokens,unpackSvAnalysis} from './sv-lex.mjs'

// Preserve lexical state across slices when a worker cannot be started.
export async function analyzeSvCooperatively(rows,initial,signal,
  yieldControl=yieldToEventLoop){
  const state={block:!!initial?.block,string:!!initial?.string}, states=[], tokens=[]
  let size=0
  for(let i=0;i<rows.length;i++){
    signal?.throwIfAborted()
    states.push({...state})
    tokens.push(svLineTokens(rows[i],state))
    size+=rows[i].length
    if(size>=32768||i%128===127){size=0;await yieldControl()}
  }
  signal?.throwIfAborted()
  return {states,tokens}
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

export function prepareSvAnalysis(rows,initial,signal,makeWorker){
  // An explicitly supplied factory has a private, non-retained worker.
  return (makeWorker?createSvAnalysisPool(makeWorker,0):defaultPool).prepare(rows,initial,signal)
}
