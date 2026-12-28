// Navigation history contains locations only. Draft text stays in the draft store.
export function createReviewNavigation(limit=100){
  let entries=[], index=-1
  const copy=entry=>({...entry})
  return {
    reset(){entries=[];index=-1},
    visit(entry){
      if(!entry?.id)return
      if(index>=0 && entries[index].id===entry.id && entries[index].offset===entry.offset){
        entries[index]=copy(entry);return
      }
      entries=entries.slice(0,index+1)
      entries.push(copy(entry))
      if(entries.length>limit)entries.shift()
      index=entries.length-1
    },
    update(entry){if(index>=0 && entries[index].id===entry?.id)entries[index]=copy(entry)},
    canStep(delta){return index+delta>=0 && index+delta<entries.length},
    step(delta){
      if(!this.canStep(delta))return null
      index+=delta
      return copy(entries[index])
    }
  }
}
