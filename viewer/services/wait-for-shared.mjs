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
