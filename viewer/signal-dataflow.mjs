// Signal path overlay for the fixed hierarchy diagram (docs/75 §6.3).
// The diagram is input only: this module never adds, moves or rewires elements.
const KINDS=new Set(['data','control','connect','clock','reset'])
const CERTAINTY=new Set(['exact','conservative','unknown'])

export function overlayPath(diagram,path){
  const nodes=new Set((diagram?.nodes||[]).map(n=>n.endpoint).filter(Boolean))
  const edgeIndex=new Map()
  for(const e of diagram?.edges||[])edgeIndex.set(e.from+' '+e.to,e.id)
  const highlightEdges=[], highlightNodes=new Set(), unsupported=[]
  for(const dep of path?.edges||[]){
    const kind=KINDS.has(dep.kind)?dep.kind:'unknown'
    const certainty=CERTAINTY.has(dep.certainty)?dep.certainty:'unknown'
    const missing=[dep.fromEndpoint,dep.toEndpoint].filter(ep=>!nodes.has(ep))
    const edgeId=edgeIndex.get(dep.fromEndpoint+' '+dep.toEndpoint)
    if(missing.length||edgeId===undefined){
      unsupported.push({dependencyRef:dep.dependencyRef,fromEndpoint:dep.fromEndpoint,toEndpoint:dep.toEndpoint,
        kind,certainty,reason:missing.length?'endpoint-not-in-diagram':'no-diagram-edge',missing})
      continue
    }
    highlightEdges.push({edgeId,dependencyRef:dep.dependencyRef,kind,certainty})
    highlightNodes.add(dep.fromEndpoint);highlightNodes.add(dep.toEndpoint)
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
