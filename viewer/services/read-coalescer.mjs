// Share and bound in-flight immutable snapshot GETs. Signal-bound reads
// retain native cancellation through body consumption.
export function createReadCoalescer(fetcher=(...args)=>fetch(...args), capacity=64, maxQueued=capacity){
  if(!Number.isSafeInteger(capacity)||capacity<1||!Number.isSafeInteger(maxQueued)||maxQueued<0)
    throw new RangeError('Invalid read limits')
  const flights=new Map(), queued=new Map(), active=new Set()
  const aborted=()=>new DOMException('Aborted','AbortError')

  function clear(){
    for(const flight of flights.values()){
      flight.cancelled=true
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
        return fetcher(flight.input,{...flight.options,signal:flight.options.signal||flight.controller.signal})
      }).then(response=>finish(response,null),error=>finish(null,error))
    }
  }
  function read(input,options={}){
    const method=(options.method||'GET').toUpperCase()
    if(typeof input!=='string'||!/^\/api\/browse\/[a-f0-9]{64}\//.test(input)||method!=='GET'||
       Object.keys(options).some(k=>!['method','headers','signal'].includes(k)))
      return fetcher(input,options)
    if(options.signal){
      // Independently cancellable reads share the capacity limit without
      // sharing a response or allowing one caller to cancel another.
      if(options.signal.aborted)return Promise.reject(aborted())
      if(active.size>=capacity&&queued.size>=maxQueued)
        return Promise.reject(new Error('Snapshot read queue is full'))
      const key=Symbol(), controller=new AbortController()
      const signal=AbortSignal.any([options.signal,controller.signal])
      const flight={input,options:{...options,signal},controller,listeners:[],cancelled:false}
      const result=new Promise((resolve,reject)=>{
        const cleanup=()=>options.signal.removeEventListener('abort',cancel)
        const cancel=()=>{
          flight.cancelled=true;controller.abort()
          flights.delete(key);queued.delete(key)
          for(const listener of flight.listeners.splice(0))listener.reject(aborted())
        }
        flight.listeners.push({resolve:value=>{cleanup();resolve(value)},reject:error=>{cleanup();reject(error)}})
        options.signal.addEventListener('abort',cancel,{once:true})
      })
      flights.set(key,flight);queued.set(key,flight);pump()
      return result
    }
    const headers=[...new Headers(options.headers).entries()].sort(([a],[b])=>a.localeCompare(b))
    const key=JSON.stringify([input,headers])
    let flight=flights.get(key)
    if(!flight){
      if(active.size>=capacity&&queued.size>=maxQueued)
        return Promise.reject(new Error('Snapshot read queue is full'))
      flight={input,options,controller:new AbortController(),listeners:[],cancelled:false}
      flights.set(key,flight);queued.set(key,flight)
    }
    const result=new Promise((resolve,reject)=>flight.listeners.push({resolve,reject}))
    pump()
    return result
  }
  return {read,clear}
}
