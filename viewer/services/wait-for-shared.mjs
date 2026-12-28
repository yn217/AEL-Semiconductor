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
export function createSharedReads(capacity=32,maxQueued=0,timeoutMs=0){
  if(!Number.isSafeInteger(capacity)||capacity<1||!Number.isSafeInteger(maxQueued)||maxQueued<0||
      !Number.isSafeInteger(timeoutMs)||timeoutMs<0||timeoutMs>2147483647)
    throw new RangeError('Invalid capacity')
  const flights=new Map(),active=new Set(),queue=new Map()
  const aborted=()=>new DOMException('Aborted','AbortError')
  function clear(){
    for(const flight of active){clearTimeout(flight.timer);flight.controller.abort()}
    for(const flight of queue.values()){
      clearTimeout(flight.timer);flight.controller.abort();flight.reject(aborted())
    }
    queue.clear()
    flights.clear()
  }
  function pump(){
    while(active.size<capacity&&queue.size){
      const [key,flight]=queue.entries().next().value
      queue.delete(key);active.add(flight)
      const finish=()=>{
        clearTimeout(flight.timer)
        flight.settled=true;active.delete(flight)
        if(flights.get(key)===flight)flights.delete(key)
        pump()
      }
      Promise.resolve().then(()=>{
        if(flight.controller.signal.aborted)throw aborted()
        return flight.load(flight.controller.signal)
      }).then(value=>{flight.resolve(value);finish()},error=>{flight.reject(error);finish()})
    }
  }
  function run(key,load,signal){
    if(signal?.aborted)return Promise.reject(signal.reason||aborted())
    let flight=flights.get(key)
    if(!flight){
      if(active.size>=capacity&&queue.size>=maxQueued)return Promise.reject(new Error('Shared read limit reached'))
      flight={controller:new AbortController(),users:0,settled:false,load}
      flight.promise=new Promise((resolve,reject)=>{flight.resolve=resolve;flight.reject=reject})
      if(timeoutMs)flight.timer=setTimeout(()=>{
        const error=new DOMException('Shared read timed out','TimeoutError')
        flight.controller.abort(error)
        if(flights.get(key)===flight)flights.delete(key)
        if(queue.get(key)===flight){queue.delete(key);flight.reject(error)}
      },timeoutMs)
      flights.set(key,flight);queue.set(key,flight);pump()
    }
    flight.users++
    const waiting=signal?AbortSignal.any([signal,flight.controller.signal]):flight.controller.signal
    return waitForShared(flight.promise,waiting).finally(()=>{
      if(--flight.users===0&&!flight.settled){
        clearTimeout(flight.timer)
        flight.controller.abort()
        if(flights.get(key)===flight)flights.delete(key)
        if(queue.get(key)===flight){queue.delete(key);flight.reject(aborted())}
      }
    })
  }
  return {run,clear}
}
