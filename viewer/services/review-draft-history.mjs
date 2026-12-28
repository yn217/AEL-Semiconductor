// Only local draft values are undoable. Persisted decisions are never removed.
// Drafts are tab-local and are restored only for the exact server-returned target/version.
export function createScopedReviewDraftStore(storage,project,limit=100,onError=()=>{}){
  const prefix='sael.review-draft.v1:'+encodeURIComponent(project)+':'
  const entries=new Map(), decisions=new Set(['APPROVE','REJECT','DEFER','REQUEST_REANALYSIS',
    'REQUEST_SPEC_CHANGE','REQUEST_EVIDENCE','REOPEN'])
  function valid(key,v){
    return typeof key==='string'&&key.length<=2048&&v&&decisions.has(v.decision)&&
      ['reason','due','owner'].every(k=>typeof v[k]==='string'&&v[k].length<=8192)
  }
  try{
    const raw=storage?.getItem(prefix+'entries')
    if(raw&&raw.length<=2000000){
      const rows=JSON.parse(raw)
      if(Array.isArray(rows))for(const row of rows.slice(-limit))
        if(Array.isArray(row)&&valid(row[0],row[1]))entries.set(row[0],row[1])
    }
  }catch{}
  let timer=null,dirty=false
  function flush(){
    if(timer!==null){clearTimeout(timer);timer=null}
    if(!dirty)return
    try{storage?.setItem(prefix+'entries',JSON.stringify([...entries]));dirty=false}
    catch{onError()}
  }
  function schedule(){
    dirty=true
    if(timer!==null)clearTimeout(timer)
    timer=setTimeout(flush,250)
  }
  return {
    flush,
    get:key=>entries.get(key),
    set(key,value){
      if(!valid(key,value))return false
      if(!entries.has(key)&&entries.size>=limit)return false
      entries.delete(key);entries.set(key,{...value})
      schedule();return true
    },
    delete(key){const removed=entries.delete(key);if(removed){dirty=true;flush()}return removed},
    clear(){
      if(timer!==null)clearTimeout(timer)
      timer=null;dirty=false;entries.clear();try{storage?.removeItem(prefix+'entries')}catch{onError()}
    }
  }
}

export function createReviewDraftHistory(limit=100){
  const entries=new Map()
  const copy=value=>({decision:value.decision,reason:value.reason,
    ...('due' in value?{due:value.due}:{}),...('owner' in value?{owner:value.owner}:{})})
  const equal=(a,b)=>a.decision===b.decision&&a.reason===b.reason&&a.due===b.due&&a.owner===b.owner
  function seed(key,value){
    if(key&&!entries.has(key))entries.set(key,{values:[copy(value)],index:0})
  }
  function record(key,value){
    if(!key)return
    seed(key,value)
    const entry=entries.get(key)
    if(equal(entry.values[entry.index],value))return
    entry.values.splice(entry.index+1)
    entry.values.push(copy(value))
    if(entry.values.length>limit)entry.values.shift()
    entry.index=entry.values.length-1
  }
  function move(key,delta){
    const entry=entries.get(key),index=entry?.index+delta
    if(!entry||index<0||index>=entry.values.length)return null
    entry.index=index
    return copy(entry.values[index])
  }
  function available(key){
    const entry=entries.get(key)
    return {undo:!!entry&&entry.index>0,redo:!!entry&&entry.index<entry.values.length-1}
  }
  return {seed,record,move,available,clear:key=>entries.delete(key),clearAll:()=>entries.clear()}
}
