// Share in-flight immutable snapshot GETs without changing fetch cancellation semantics.
export function createReadCoalescer(fetcher=(...args)=>fetch(...args), capacity=64){
  const flights=new Map()
  function clear(){
    for(const flight of flights.values()){
      flight.controller.abort()
      for(const listener of flight.listeners)listener.reject(new DOMException('Aborted','AbortError'))
      flight.listeners.length=0
    }
    flights.clear()
  }
  function read(input,options={}){
    const method=(options.method||'GET').toUpperCase()
    // Signal-bound reads retain native cancellation through body consumption.
    if(options.signal||typeof input!=='string'||!/^\/api\/browse\/[a-f0-9]{64}\//.test(input)||method!=='GET'||
       Object.keys(options).some(k=>!['method','headers'].includes(k)))
      return fetcher(input,options)
    const headers=[...new Headers(options.headers).entries()].sort(([a],[b])=>a.localeCompare(b))
    const key=JSON.stringify([input,headers])
    const existing=flights.get(key)
    if(!existing&&flights.size>=capacity)return fetcher(input,options)
    const flight=existing||{controller:new AbortController(),listeners:[]}
    if(!existing){
      flights.set(key,flight)
      const finish=(response,error)=>{
        if(flights.get(key)===flight)flights.delete(key)
        const listeners=flight.listeners.splice(0)
        if(error){for(const listener of listeners)listener.reject(error);return}
        if(!listeners.length){response.body?.cancel().catch(()=>{});return}
        try{
          // Clone every response before any consumer can lock the original body.
          const copies=listeners.map((_,i)=>i===listeners.length-1?response:response.clone())
          listeners.forEach((listener,i)=>listener.resolve(copies[i]))
        }catch(e){for(const listener of listeners)listener.reject(e)}
      }
      Promise.resolve().then(()=>fetcher(input,{...options,signal:flight.controller.signal}))
        .then(response=>finish(response,null),error=>finish(null,error))
    }
    return new Promise((resolve,reject)=>flight.listeners.push({resolve,reject}))
  }
  return {read,clear}
}
