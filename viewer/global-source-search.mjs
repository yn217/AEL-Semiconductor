// Search immutable source pages in catalog order with bounded look-ahead.
export async function nextBatchedGlobalSourcePage(cursor,readPage,signal,progress=()=>{}){
  let position=cursor
  while(position){
    signal.throwIfAborted()
    const page=await readPage(position,signal)
    signal.throwIfAborted()
    progress(page.index,page.total)
    if(page.items.length||!page.next)return page
    position=page.next
  }
  return {file:null,items:[],next:null}
}

export async function nextGlobalSourcePage(files, cursor, readPage, signal, progress=()=>{}) {
  const controller=new AbortController()
  const abort=()=>controller.abort()
  if(signal.aborted)abort()
  else signal.addEventListener('abort',abort,{once:true})
  const pending=new Map()
  const first={line:1,column:1}
  let index=cursor.index, position=cursor.position
  function warm(from){
    for(let i=from;i<Math.min(files.length,from+3);i++){
      if(!pending.has(i))pending.set(i,Promise.resolve().then(()=>readPage(files[i],first,controller.signal))
        .then(value=>({value}),error=>({error})))
    }
  }
  try{
    while(index<files.length){
      controller.signal.throwIfAborted()
      progress(index,files.length)
      let result
      if(position.line===1&&position.column===1){
        warm(index)
        const entry=await pending.get(index)
        pending.delete(index)
        if(entry.error)throw entry.error
        result=entry.value
      }else result=await readPage(files[index],position,controller.signal)
      controller.signal.throwIfAborted()
      const next=result.next?{index,position:result.next}:
        index+1<files.length?{index:index+1,position:first}:null
      if(result.items.length)return {file:files[index],items:result.items,next,index}
      if(result.next)position=result.next
      else {index++;position=first}
    }
    return {file:null,items:[],next:null,index:files.length}
  }finally{
    controller.abort()
    signal.removeEventListener('abort',abort)
  }
}
