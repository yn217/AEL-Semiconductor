// Preserve repeated navigation while an earlier range request is in flight.
export function createRelatedStepQueue({context,move,cancel=()=>{},boundary=()=>{},error=()=>{}}){
  let pending=[],activeKey=null,running=false,generation=0
  function reset(){
    generation++
    pending=[]
    activeKey=null
    running=false
    cancel()
  }
  async function drain(){
    if(running)return
    const ticket=generation
    running=true
    try{
      while(pending.length){
        const {key,step}=pending.shift()
        if(key!==context())continue
        activeKey=key
        let moved, failed=false
        try{moved=await move(step)}
        catch(e){
          if(ticket!==generation)return
          failed=true
          if(e?.name!=='AbortError'&&key===context())error(e)
          moved=false
        }
        if(ticket!==generation)return
        if(!moved){
          if(failed)pending=pending.filter(item=>item.key!==key)
          else{
            // Drop repeated attempts at this boundary, keeping a reversal.
            while(pending[0]?.key===key&&pending[0].step===step)pending.shift()
          }
          if(!failed&&key===context())boundary(step)
        }
        activeKey=null
      }
    }finally{if(ticket===generation){activeKey=null;running=false}}
  }
  return {
    reset,
    enqueue(step){
      if(step!==1&&step!==-1)return false
      const key=context()
      if(activeKey!==null&&activeKey!==key)reset()
      pending=pending.filter(item=>item.key===key)
      if(pending.length>=256)return false
      pending.push({key,step})
      void drain()
      return true
    }
  }
}
