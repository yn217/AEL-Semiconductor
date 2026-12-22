// Preserve repeated navigation while an earlier range request is in flight.
export function createRelatedStepQueue({context,move,cancel=()=>{},boundary=()=>{},error=()=>{}}){
  let pending=[],activeKey=null,running=false
  async function drain(){
    if(running)return
    running=true
    try{
      while(pending.length){
        const {key,step}=pending.shift()
        if(key!==context())continue
        activeKey=key
        let moved, failed=false
        try{moved=await move(step)}
        catch(e){
          failed=true
          if(e?.name!=='AbortError'&&key===context())error(e)
          moved=false
        }
        if(!moved){
          pending=pending.filter(item=>item.key!==key)
          if(!failed&&key===context())boundary(step)
        }
        activeKey=null
      }
    }finally{activeKey=null;running=false}
  }
  return {
    enqueue(step){
      if(step!==1&&step!==-1)return false
      const key=context()
      if(activeKey!==null&&activeKey!==key){pending=[];cancel()}
      pending=pending.filter(item=>item.key===key)
      if(pending.length>=256)return false
      pending.push({key,step})
      void drain()
      return true
    }
  }
}
