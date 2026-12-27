function waitForRetry(ms,signal){
  return new Promise((resolve,reject)=>{
    if(signal?.aborted){reject(signal.reason);return}
    const done=()=>{signal?.removeEventListener('abort',abort);resolve()}
    const timer=setTimeout(done,ms)
    function abort(){clearTimeout(timer);signal.removeEventListener('abort',abort);reject(signal.reason)}
    signal?.addEventListener('abort',abort,{once:true})
  })
}

async function loadWithDeadline(load, signal) {
  const controller = new AbortController()
  const abort = () => controller.abort(signal.reason)
  if (signal?.aborted) abort()
  else signal?.addEventListener('abort', abort, {once: true})
  const timer = setTimeout(() => controller.abort(
    new DOMException('解析要求がタイムアウトしました。', 'TimeoutError')
  ), 10000)
  try {
    return await load(controller.signal)
  } finally {
    clearTimeout(timer)
    signal?.removeEventListener('abort', abort)
  }
}

export async function pollAnalysis(load,{signal,isCurrent=()=>true,onWait=()=>{},wait=waitForRetry}={}){
  const delays=[400,800,1600,3200,5000,5000]
  for(let attempt=0;attempt<=delays.length;attempt++){
    signal?.throwIfAborted()
    if(!isCurrent())return null
    const result=await loadWithDeadline(load,signal)
    signal?.throwIfAborted()
    if(!isCurrent())return null
    if(!['running','busy'].includes(result.state))return result
    if(attempt===delays.length)throw Error('解析待ちが続いています。後で再取得してください。')
    onWait(result.state,attempt+1)
    await wait(delays[attempt],signal)
  }
}
