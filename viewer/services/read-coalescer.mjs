// Share and bound in-flight immutable snapshot GETs. Signal-bound reads
// retain native cancellation through body consumption.
export function createReadCoalescer(fetcher=(...args)=>fetch(...args), capacity=64, maxQueued=capacity, timeoutMs=30000){
  if(!Number.isSafeInteger(capacity)||capacity<1||!Number.isSafeInteger(maxQueued)||maxQueued<0||
      !Number.isSafeInteger(timeoutMs)||timeoutMs<0||timeoutMs>2147483647)
    throw new RangeError('Invalid read limits')
  const flights=new Map(), queued=new Map(), active=new Set(), signalIds=new WeakMap()
  let nextSignalId=0
  const aborted=()=>new DOMException('Aborted','AbortError')

  function clear(){
    for(const flight of flights.values()){
      flight.cancelled=true
      flight.cleanup?.()
      flight.controller.abort()
      for(const listener of flight.listeners.splice(0))listener.reject(aborted())
    }
    // Aborted fetches can settle asynchronously (or ignore abort in a custom
    // fetcher). Keep their slots until finish() releases them.
    flights.clear();queued.clear()
  }
  function pump(){
    while(active.size<capacity&&queued.size){
      const [key,flight]=queued.entries().next().value
      queued.delete(key);active.add(flight)
      const finish=(response,error)=>{
        flight.cleanup?.()
        if(flights.get(key)===flight)flights.delete(key)
        const listeners=flight.listeners.splice(0)
        if(flight.cancelled||!listeners.length)response?.body?.cancel().catch(()=>{})
        else if(error){for(const listener of listeners)listener.reject(error)}
        else try{
          // Clone every response before any consumer can lock the original.
          const copies=listeners.map((_,i)=>i===listeners.length-1?response:response.clone())
          listeners.forEach((listener,i)=>listener.resolve(copies[i]))
        }catch(e){for(const listener of listeners)listener.reject(e)}
        if(active.delete(flight))pump()
      }
      Promise.resolve().then(()=>{
        if(flight.cancelled)throw aborted()
        return fetcher(flight.input,{...flight.options,signal:flight.options.signal?
          AbortSignal.any([flight.options.signal,flight.controller.signal]):flight.controller.signal})
      }).then(response=>finish(response,null),error=>finish(null,error))
    }
  }
  function read(input,options={}){
    const method=(options.method||'GET').toUpperCase()
    if(typeof input!=='string'||!/^\/api\/browse\/[a-f0-9]{64}\//.test(input)||method!=='GET'||
       Object.keys(options).some(k=>!['method','headers','signal'].includes(k)))
      return fetcher(input,options)
    if(options.signal?.aborted)return Promise.reject(aborted())
    // Requests using the same cancellation scope can share transport safely.
    // Distinct signals remain independent even for identical URLs.
    let signalId=null
    if(options.signal){
      if(!signalIds.has(options.signal))signalIds.set(options.signal,++nextSignalId)
      signalId=signalIds.get(options.signal)
    }
    const headers=[...new Headers(options.headers).entries()].sort(([a],[b])=>a.localeCompare(b))
    const key=JSON.stringify([input,headers,signalId])
    let flight=flights.get(key)
    if(!flight){
      if(active.size>=capacity&&queued.size>=maxQueued)
        return Promise.reject(new Error('Snapshot read queue is full'))
      flight={input,options,controller:new AbortController(),listeners:[],cancelled:false}
      flights.set(key,flight);queued.set(key,flight)
      let timer
      const cancel=(reason=aborted())=>{
        if(flight.cancelled)return
        flight.cancelled=true;flight.controller.abort(reason)
        if(flights.get(key)===flight)flights.delete(key)
        if(queued.get(key)===flight)queued.delete(key)
        for(const listener of flight.listeners.splice(0))listener.reject(reason)
        flight.cleanup?.()
      }
      const onAbort=()=>cancel(options.signal.reason||aborted())
      flight.cleanup=()=>{
        clearTimeout(timer)
        options.signal?.removeEventListener('abort',onAbort)
      }
      options.signal?.addEventListener('abort',onAbort,{once:true})
      if(timeoutMs)timer=setTimeout(()=>cancel(new DOMException('Snapshot read timed out','TimeoutError')),timeoutMs)
    }
    const result=new Promise((resolve,reject)=>flight.listeners.push({resolve,reject}))
    pump()
    return result
  }
  return {read,clear}
}
