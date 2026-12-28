// Cancel this consumer's wait without cancelling a shared prefetch.
export function waitForShared(promise,signal){
  if(!signal)return Promise.resolve(promise)
  const reason=()=>signal.reason||new DOMException('Aborted','AbortError')
  if(signal.aborted){
    Promise.resolve(promise).catch(()=>{})
    return Promise.reject(reason())
  }
  return new Promise((resolve,reject)=>{
    const abort=()=>reject(reason())
    signal.addEventListener('abort',abort,{once:true})
    Promise.resolve(promise).then(value=>{
      signal.removeEventListener('abort',abort)
      resolve(value)
    },error=>{
      signal.removeEventListener('abort',abort)
      reject(error)
    })
  })
}

// Share only in-flight work. Each consumer can cancel independently; the
// underlying request is cancelled once nobody is waiting for it.
export function createSharedReads(capacity=32){
  if(!Number.isSafeInteger(capacity)||capacity<1)throw new RangeError('Invalid capacity')
  const flights=new Map(),active=new Set()
  const aborted=()=>new DOMException('Aborted','AbortError')
  function clear(){
    for(const flight of active)flight.controller.abort()
    flights.clear()
  }
  function run(key,load,signal){
    if(signal?.aborted)return Promise.reject(signal.reason||aborted())
    let flight=flights.get(key)
    if(!flight){
      if(active.size>=capacity)return Promise.reject(new Error('Shared read limit reached'))
      flight={controller:new AbortController(),users:0,settled:false}
      flights.set(key,flight);active.add(flight)
      flight.promise=Promise.resolve().then(()=>{
        if(flight.controller.signal.aborted)throw aborted()
        return load(flight.controller.signal)
      })
      const finish=()=>{
        flight.settled=true;active.delete(flight)
        if(flights.get(key)===flight)flights.delete(key)
      }
      flight.promise.then(finish,finish)
    }
    flight.users++
    const waiting=signal?AbortSignal.any([signal,flight.controller.signal]):flight.controller.signal
    return waitForShared(flight.promise,waiting).finally(()=>{
      if(--flight.users===0&&!flight.settled){
        flight.controller.abort()
        if(flights.get(key)===flight)flights.delete(key)
      }
    })
  }
  return {run,clear}
}
