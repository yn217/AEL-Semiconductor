export const LAYOUT_SAVE_DEBOUNCE_MS=300

// Writes pending layout values; a failed write keeps the stored value untouched and reports it.
export function createLayoutSaver(storage,onFailure,delay=LAYOUT_SAVE_DEBOUNCE_MS){
  const pending=new Map()
  let timer=0
  function flush(){
    clearTimeout(timer);timer=0
    for(const [key,value] of [...pending]){
      pending.delete(key)
      try{storage.setItem(key,value)}catch(error){onFailure?.({key,value,error})}
    }
  }
  return {
    schedule(key,value){
      pending.set(key,String(value))
      clearTimeout(timer);timer=setTimeout(flush,delay)
    },
    flush,
    pendingCount:()=>pending.size
  }
}
