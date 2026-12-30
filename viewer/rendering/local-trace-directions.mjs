// Eager snapshots use the same directional summaries as the indexed API.
// Cache once per immutable target array; scrolling only performs binary searches.
const cache=new WeakMap()
const lastLine=s=>s.endLine-Number(s.endLine>s.startLine&&s.endColumn===1)
function lowerBound(rows,line,field){
  let lo=0,hi=rows.length
  while(lo<hi){const mid=(lo+hi)>>>1;if(rows[mid][field]<line)lo=mid+1;else hi=mid}
  return lo
}
function indexRanges(rows){
  return [rows.sort((a,b)=>a.start-b.start),[...rows].sort((a,b)=>a.end-b.end)]
}
function range(anchor,owner){
  const span=anchor.snapshot.span
  return {start:span.startLine,end:lastLine(span),target:{artifact:anchor.artifact,span,owner}}
}
function directions([starts,ends],window,artifact,state){
  const above=lowerBound(ends,window.first,'end'),below=lowerBound(starts,window.last+1,'start')
  return {above,below:starts.length-below,state,artifact,
    aboveTarget:above?ends[above-1].target:null,belowTarget:below<starts.length?starts[below].target:null}
}
export function localTraceDirections(impact,requirement,lookup,{artifact,sourceArtifact,sourceWindow,destinationWindow,state,onlyAnchor,selectedTraces}){
  const targets=impact?.targets
  if(!targets||!sourceWindow||!destinationWindow||!sourceArtifact||!artifact)return null
  let indexes=cache.get(targets)
  if(!indexes){indexes=new Map();cache.set(targets,indexes)}
  const key=JSON.stringify([requirement.id,artifact,sourceArtifact,state,onlyAnchor||null,selectedTraces?.size?[...selectedTraces].sort():null])
  let index=indexes.get(key)
  if(!index){
    const destinations=[],seen=new Set()
    for(const target of targets){
      const anchor=target.anchor
      if(!anchor?.valid||anchor.artifact!==artifact||onlyAnchor&&anchor.id!==onlyAnchor)continue
      const refs=state==='stale'?(target.staleRefs||[]):(target.renderRefs||target.refs||[])
      for(const ref of refs){
        if(ref.node?.id!==requirement.id||
          (state==='selected'?!['approved','proposed'].includes(ref.t?.reviewState):ref.t?.reviewState!==state)||
          selectedTraces?.size&&!selectedTraces.has(ref.t.id))continue
        const id=JSON.stringify([ref.t.id,anchor.id])
        if(!seen.has(id)){seen.add(id);destinations.push(range(anchor,requirement.id))}
      }
    }
    const sources=[]
    if(destinations.length){
      const seenSources=new Set()
      for(const id of requirement.sourceAnchors||[]){
        const anchor=lookup(id)
        if(anchor?.valid&&anchor.artifact===sourceArtifact&&!seenSources.has(id)){
          seenSources.add(id);sources.push(range(anchor,requirement.id))
        }
      }
    }
    index=[indexRanges(destinations),indexRanges(sources)]
    if(indexes.size>=4)indexes.delete(indexes.keys().next().value)
    indexes.set(key,index)
  }
  const result=directions(index[0],destinationWindow,artifact,state)
  result.source=directions(index[1],sourceWindow,sourceArtifact,state)
  return result
}
export function localTraceDirectionStates(impact,requirement,lookup,options){
  if(options.selectedTraces?.size){
    const selected=localTraceDirections(impact,requirement,lookup,{...options,state:'selected'})
    return selected?{...selected,states:{selected}}:null
  }
  const states={}
  for(const state of ['approved','proposed','stale'])
    states[state]=localTraceDirections(impact,requirement,lookup,{...options,state})
  const current=states[options.state]
  return current?{...current,states}:null
}
