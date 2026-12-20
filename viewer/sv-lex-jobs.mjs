import {svWindowAnalysis,svLineTokens,unpackSvAnalysis} from './sv-lex.mjs'

// Preserve lexical state across slices when a worker cannot be started.
export async function analyzeSvCooperatively(rows,initial,signal,
  yieldControl=()=>new Promise(resolve=>setTimeout(resolve,0))){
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

// Keep dense source windows off the interaction thread. Abort terminates the
// worker because a synchronous lexer cannot receive a cancellation message.
export function prepareSvAnalysis(rows,initial,signal,makeWorker=()=>new Worker('/sv-lex-worker.mjs',{type:'module'})){
  if(signal?.aborted)return Promise.reject(new DOMException('Superseded','AbortError'))
  let size=0
  for(const row of rows)size+=row.length
  if(size<32768)return Promise.resolve(svWindowAnalysis(rows,initial))
  return new Promise((resolve,reject)=>{
    let worker
    const fallback=()=>{analyzeSvCooperatively(rows,initial,signal).then(resolve,reject)}
    try{worker=makeWorker()}catch{fallback();return}
    function finish(){signal?.removeEventListener('abort',abort);worker.terminate()}
    function abort(){finish();reject(new DOMException('Superseded','AbortError'))}
    signal?.addEventListener('abort',abort,{once:true})
    worker.onmessage=({data})=>{
      finish()
      if(data.packed)resolve(unpackSvAnalysis(data.packed))
      else if(data.analysis)resolve(data.analysis)
      else fallback()
    }
    worker.onerror=()=>{finish();fallback()}
    try{worker.postMessage({rows,initial})}catch{finish();fallback()}
  })
}
