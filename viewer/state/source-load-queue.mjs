// Share identical in-progress source renders. Explicit jumps and window moves
// always start a new render, even when their keys match.
// Abort obsolete I/O before waiting for a new selection's index to be built.
export function supersedesSourceRequest(request,art,active,primary,requested,windowMove){
  return !!request&&!request.signal.aborted&&(
    request.renderArt!==art||request.renderActive!==active||request.renderPrimary!==primary||
    requested!=null||!!windowMove)
}

export function createSourceLoadQueue(){
  const pending=new Map()
  return {
    forget(id){pending.delete(id)},
    run(id,key,start,reusable=true){
      const prior=pending.get(id)
      if(reusable&&prior?.reusable&&key.length===prior.key.length&&
        key.every((value,index)=>Object.is(value,prior.key[index])))return prior.promise
      let resolve,reject
      const result=new Promise((yes,no)=>{resolve=yes;reject=no})
      const entry={key,reusable,promise:null}
      entry.promise=result.finally(()=>{
        if(pending.get(id)===entry)pending.delete(id)
      })
      pending.set(id,entry)
      // Starting a render can synchronously trigger another load. Publish the
      // entry first so that the nested load can share or supersede it.
      try{resolve(start())}catch(error){reject(error)}
      return entry.promise
    }
  }
}
