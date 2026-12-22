// A 409 must reload the thread but keep the unsent text.
export function postOutcome(draft,response){
  if(response.status===409)return {action:'reload',keepDraft:true,draft}
  if(response.ok)return {action:'done',keepDraft:false,draft:''}
  return {action:'retry',keepDraft:true,draft}
}

// A thread whose snapshot differs shows candidates only; the anchor never moves on its own.
export function anchorView(thread,currentSnapshotId,candidates={}){
  if(thread.baseSnapshotId===currentSnapshotId)return thread.anchorRefs.map(id=>({id,state:'current'}))
  return thread.anchorRefs.map(id=>{
    const list=candidates[id]||[]
    return {id,state:list.length?'candidates':'unknown',candidates:list}
  })
}
