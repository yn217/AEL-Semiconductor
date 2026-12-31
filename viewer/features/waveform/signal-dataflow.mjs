// Signal path overlay for the fixed hierarchy diagram (docs/75 §6.3).
// The diagram is input only: this module never adds, moves or rewires elements.
const KINDS=new Set(['data','control','connect','clock','reset'])
const CERTAINTY=new Set(['exact','conservative','unknown'])

// Diagram endpoints may be serialized names or the endpoint objects returned by Core.
export function endpointKey(ep){
  if(typeof ep==='string')return ep
  const signal=ep?.signalRef??ep?.portOrSignalRef
  return ep?.instanceRef&&signal ? ep.instanceRef+'.'+signal : null
}

function endpointIdentity(ep){
  const key=endpointKey(ep)
  if(!key||ep?.dynamic)return null
  return JSON.stringify([key,ep?.range??null,ep?.reversed===true])
}

// Reuse the recorded endpoint selection without converting an unpacked index
// to a packed slice. Dynamic selections cannot be reconstructed.
export function endpointTraceSelection(ep){
  if(!ep?.instanceRef||!ep.signalRef||ep.dynamic)return null
  if(ep.range==null)return {kind:'whole'}
  if(Array.isArray(ep.range)&&ep.range.length===2&&ep.range[0]==='index'&&Number.isSafeInteger(ep.range[1]))
    return {kind:'unpacked_index',index:ep.range[1]}
  if(!Array.isArray(ep.range)||ep.range.length!==2||!ep.range.every(Number.isSafeInteger))return null
  const [low,high]=ep.range
  return {kind:'packed_slice',msb:ep.reversed?low:high,lsb:ep.reversed?high:low}
}

export function overlayPath(diagram,path){
  const nodes=new Set((diagram?.nodes||[]).map(n=>endpointKey(n.endpoint)).filter(Boolean))
  const edgeIndex=new Map()
  for(const e of diagram?.edges||[]){
    const key=JSON.stringify([endpointKey(e.from),endpointKey(e.to)])
    if(!edgeIndex.has(key))edgeIndex.set(key,[])
    edgeIndex.get(key).push(e)
  }
  const highlightEdges=[], highlightNodes=new Set(), unsupported=[]
  for(const dep of path?.edges||[]){
    const kind=KINDS.has(dep.kind)?dep.kind:'unknown'
    const certainty=CERTAINTY.has(dep.certainty)?dep.certainty:'unknown'
    const from=endpointKey(dep.fromEndpoint), to=endpointKey(dep.toEndpoint)
    const missing=[from,to].filter(ep=>!ep||!nodes.has(ep))
    const candidates=(edgeIndex.get(JSON.stringify([from,to]))||[]).filter(e=>
      endpointIdentity(e.from)!==null&&endpointIdentity(e.from)===endpointIdentity(dep.fromEndpoint)&&
      endpointIdentity(e.to)!==null&&endpointIdentity(e.to)===endpointIdentity(dep.toEndpoint))
    const identified=dep.dependencyRef==null?[]:candidates.filter(e=>e.dependencyRef===dep.dependencyRef)
    const fallback=candidates.length===1&&(candidates[0].dependencyRef==null||
      candidates[0].dependencyRef===dep.dependencyRef)?candidates[0].id:undefined
    const edgeId=identified.length===1?identified[0].id:fallback
    if(missing.length||edgeId===undefined){
      unsupported.push({dependencyRef:dep.dependencyRef,fromEndpoint:dep.fromEndpoint,toEndpoint:dep.toEndpoint,
        kind,certainty,reason:missing.length?'endpoint-not-in-diagram':candidates.length>1?'ambiguous-diagram-edge':'no-diagram-edge',missing})
      continue
    }
    highlightEdges.push({edgeId,dependencyRef:dep.dependencyRef,kind,certainty})
    highlightNodes.add(from);highlightNodes.add(to)
  }
  return {highlightEdges,highlightNodes:[...highlightNodes],unsupported,
    cssClass:e=>`signal-path ${e.kind} ${e.certainty}`}
}

export function enterHierarchy(state,instanceRef){
  const parentPath=[...(state.parentPath||[])]
  if(state.current!==undefined&&state.current!==instanceRef&&!parentPath.includes(state.current))parentPath.push(state.current)
  return {parentPath,current:instanceRef,selection:state.selection??null}
}

export function leaveHierarchy(state){
  const parentPath=[...(state.parentPath||[])]
  if(!parentPath.length)return {...state,parentPath}
  return {parentPath,current:parentPath.pop(),selection:state.selection??null}
}

export function assignPanes(left,right){
  const ok=new Set(['rtl','diagram','spec'])
  if(!ok.has(left)||!ok.has(right))return {ok:false,reason:'unknown-pane'}
  const rtl=(left==='rtl')+(right==='rtl')
  if(rtl!==1)return {ok:false,reason:'need-exactly-one-rtl'}
  return {ok:true,left,right}
}

export const editorConnection=()=>({available:false,reason:'diagram-editor-contract-95-not-decided'})

// Ignore superseded responses without discarding the last successful view on failure.
export function createPathSession(){
  let sequence=0, current=null, context=null
  return {
    begin(snapshotId,profileId){
      context={snapshotId,profileId}
      return {sequence:++sequence,...context}
    },
    accept(ticket,path){
      if(ticket.sequence!==sequence||ticket.snapshotId!==context?.snapshotId||
        ticket.profileId!==context?.profileId||path?.snapshotId!==ticket.snapshotId||
        path?.profileId!==ticket.profileId)return false
      current=path
      return true
    },
    fail(ticket){return ticket.sequence===sequence?{status:'error',previous:current}:{status:'stale',previous:current}},
    get current(){return current}
  }
}
