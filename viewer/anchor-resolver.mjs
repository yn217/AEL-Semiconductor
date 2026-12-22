import {yieldToEventLoop} from './cooperative-yield.mjs'
// Resolve large source-anchor lists in slices. The initial result is a
// navigation preview; callers must indicate that highlighting is pending.
export function createAnchorResolver({lookup,revision=()=>0,
  yieldControl=yieldToEventLoop,onReady=()=>{}}){
  const cache=new WeakMap()
  return function read(ids,isCurrent=()=>true){
    const version=revision()
    let entry=cache.get(ids)
    if(entry?.version===version&&!entry.canceled)return entry
    const preview=[]
    for(let i=0;i<Math.min(ids.length,64);i++){
      const anchor=lookup(ids[i])
      if(anchor?.valid)preview.push(anchor)
    }
    entry={version,ranges:preview,pending:true,canceled:false}
    cache.set(ids,entry)
    const own=entry
    void (async()=>{
      const ranges=[]
      for(let first=0;first<ids.length;first+=2048){
        await yieldControl()
        if(!isCurrent()||revision()!==version){own.canceled=true;break}
        for(let i=first;i<Math.min(first+2048,ids.length);i++){
          const anchor=lookup(ids[i])
          if(anchor?.valid)ranges.push(anchor)
        }
      }
      if(!own.canceled)own.ranges=ranges
      own.pending=false
      if(isCurrent())onReady()
    })().catch(()=>{
      own.canceled=true;own.pending=false
      if(isCurrent())onReady()
    })
    return entry
  }
}
