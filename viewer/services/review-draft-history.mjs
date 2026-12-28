// Only local draft values are undoable. Persisted decisions are never removed.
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
