import {svWindowAnalysis,unpackSvAnalysis} from './sv-lex.mjs'

// Keep dense source windows off the interaction thread. Abort terminates the
// worker because a synchronous lexer cannot receive a cancellation message.
export function prepareSvAnalysis(rows,initial,signal,makeWorker=()=>new Worker('/sv-lex-worker.mjs',{type:'module'})){
  if(signal?.aborted)return Promise.reject(new DOMException('Superseded','AbortError'))
  let size=0
  for(const row of rows)size+=row.length
  if(size<32768)return Promise.resolve(svWindowAnalysis(rows,initial))
  return new Promise((resolve,reject)=>{
    let worker
    try{worker=makeWorker()}catch{resolve(svWindowAnalysis(rows,initial));return}
    function finish(){signal?.removeEventListener('abort',abort);worker.terminate()}
    function abort(){finish();reject(new DOMException('Superseded','AbortError'))}
    signal?.addEventListener('abort',abort,{once:true})
    worker.onmessage=({data})=>{
      finish()
      if(data.packed)resolve(unpackSvAnalysis(data.packed))
      else if(data.analysis)resolve(data.analysis)
      else resolve(svWindowAnalysis(rows,initial))
    }
    worker.onerror=()=>{finish();resolve(svWindowAnalysis(rows,initial))}
    try{worker.postMessage({rows,initial})}catch{finish();resolve(svWindowAnalysis(rows,initial))}
  })
}
