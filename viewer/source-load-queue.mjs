// Share identical in-progress source renders. Explicit jumps and window moves
// always start a new render, even when their keys match.
export function createSourceLoadQueue(){
  const pending=new Map()
  return {
    forget(id){pending.delete(id)},
    run(id,key,start,reusable=true){
      const prior=pending.get(id)
      if(reusable&&prior?.reusable&&key.length===prior.key.length&&
        key.every((value,index)=>Object.is(value,prior.key[index])))return prior.promise
      const entry={key,reusable,promise:null}
      let result
      try{result=start()}catch(error){result=Promise.reject(error)}
      entry.promise=Promise.resolve(result).finally(()=>{
        if(pending.get(id)===entry)pending.delete(id)
      })
      pending.set(id,entry)
      return entry.promise
    }
  }
}
