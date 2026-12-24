// Yield a task turn without paying the nested timer clamp where supported.
// scheduler.yield preserves browser task priority. MessageChannel is the
// browser fallback, and setImmediate serves non-browser test environments.
export function yieldToEventLoop(){
  if(globalThis.scheduler?.yield)return globalThis.scheduler.yield()
  if(typeof globalThis.setImmediate==='function')return new Promise(resolve=>globalThis.setImmediate(resolve))
  if(typeof globalThis.MessageChannel==='function')return new Promise(resolve=>{
    const channel=new MessageChannel()
    channel.port1.onmessage=()=>{channel.port1.close();channel.port2.close();resolve()}
    channel.port2.postMessage(null)
  })
  return new Promise(resolve=>setTimeout(resolve,0))
}
