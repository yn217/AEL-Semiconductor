// Keep completed workers warm. Termination preempts synchronous indexing
// when a newer selection supersedes an in-flight job.
export function createHighlightJobs(makeWorker) {
  const active=new Map(), idle=new Map()
  let ticket=0
  function cancel(pane) {
    const job=active.get(pane)
    if(!job)return
    active.delete(pane)
    job.worker.terminate()
    job.reject(new DOMException('Superseded','AbortError'))
  }
  function run(pane,artifact,ranges,owner,packed=null) {
    cancel(pane)
    return new Promise((resolve,reject)=>{
      const worker=idle.get(pane)||makeWorker()
      idle.delete(pane)
      const id=++ticket
      const finish=(reuse)=>{
        if(active.get(pane)?.ticket!==id)return false
        active.delete(pane)
        worker.onmessage=worker.onerror=null
        if(reuse)idle.set(pane,worker)
        else worker.terminate()
        return true
      }
      active.set(pane,{worker,reject,ticket:id,owner,artifact})
      worker.onmessage=({data})=>{
        if(data.ticket!==id||!finish(true))return
        if(data.error)reject(Error(data.error))
        else resolve(data.index)
      }
      worker.onerror=()=>{if(finish(false))reject(Error('範囲索引を作成できません。'))}
      try {
        if(packed) {
          const coordinates=packed.spans instanceof Float64Array?packed.spans:Float64Array.from(packed.spans)
          worker.postMessage({ticket:id,artifact,packed:coordinates},[coordinates.buffer])
        } else {
          // Transfer coordinates instead of cloning a tree of span objects.
          const coordinates=new Float64Array(ranges.length*4)
          for(let i=0;i<ranges.length;i++){
            const s=ranges[i].snapshot.span, p=i*4
            coordinates[p]=s.startLine;coordinates[p+1]=s.startColumn
            coordinates[p+2]=s.endLine;coordinates[p+3]=s.endColumn
          }
          worker.postMessage({ticket:id,artifact,packed:coordinates},[coordinates.buffer])
        }
      } catch(error) {if(finish(false))reject(error)}
    })
  }
  function close() {
    for(const pane of active.keys())cancel(pane)
    for(const worker of idle.values())worker.terminate()
    idle.clear()
  }
  return {get:pane=>active.get(pane),cancel,run,close}
}
