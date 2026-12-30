// Search immutable source pages in catalog order with bounded look-ahead.
// Page cursors are immutable. Saved searches can share this stack without
// copying every previous page on each navigation.
export function rememberSourcePage(history,position){
  return {position,previous:history}
}

function advances(from,to){
  if(!Number.isSafeInteger(to.index)||to.index<0||!Number.isSafeInteger(from.index))return false
  if(to.index!==from.index)return to.index>from.index
  const a=from.position,b=to.position
  return !!a&&!!b&&Number.isSafeInteger(b.line)&&Number.isSafeInteger(b.column)&&
    b.line>0&&b.column>0&&(b.line>a.line||b.line===a.line&&b.column>a.column)
}
function requireProgress(from,to){
  if(to&&!advances(from,to))throw Error('検索カーソルが進みません。検索を最初からやり直してください。')
}
export async function nextBatchedGlobalSourcePage(cursor,readPage,signal,progress=()=>{}){
  let position=cursor
  while(position){
    signal.throwIfAborted()
    const page=await readPage(position,signal)
    signal.throwIfAborted()
    requireProgress(position,page.next)
    progress(page.index,page.total,page.next,position)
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
      progress(index,files.length,{index,position},{index,position})
      let result
      if(position.line===1&&position.column===1){
        warm(index)
        const entry=await pending.get(index)
        pending.delete(index)
        if(entry.error)throw entry.error
        result=entry.value
      }else result=await readPage(files[index],position,controller.signal)
      controller.signal.throwIfAborted()
      if(result.next)requireProgress({index,position},{index,position:result.next})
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
