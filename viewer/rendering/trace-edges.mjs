import {yieldToEventLoop} from '../services/cooperative-yield.mjs'
import {createIntervalWindow,createIntervalWindowCooperatively} from './interval-window.mjs'
import {sourceColumns} from '../features/spec-rtl/source-window.mjs'
// Source spans have an exclusive end column. A span ending at column 1
// touches no text on that final line.
const lastSpanLine=span=>span.endLine-Number(span.endLine>span.startLine&&span.endColumn===1)
// The link bar limits its preview. Locally hydrated comparisons retain the
// complete set of drawable references separately from that preview.
const drawingRefs=target=>target.renderRefs||target.refs||[]
// A trace relates a requirement's source anchors to implementation anchors.
// These edges describe that relationship, without asserting a finer pairing.
export function candidateRanges(impact,artifact){
  const ranges=[],seen=new Set()
  function add(anchor){
    if(anchor?.valid&&anchor.artifact===artifact&&!seen.has(anchor.id)){
      seen.add(anchor.id);ranges.push(anchor)
    }
  }
  // The preview can live outside the currently loaded impact page.
  add(impact?.previewAnchor)
  for(const target of impact?.targets||[]){
    if(target.anyProposed??target.refs?.some(ref=>ref.t?.reviewState==='proposed'))add(target.anchor)
  }
  return ranges
}

const targetIndexes=new WeakMap()
const directTargetIndexes=new WeakMap()

// Timers alone can drain many tasks before the browser presents a frame.
// Periodically offer a rendering opportunity, with a timeout for hidden tabs.
function createTraceYield(){
  let turns=0
  return ()=>{
    if(++turns%8||typeof requestAnimationFrame!=='function')return yieldToEventLoop()
    return new Promise(resolve=>{
      let frame
      const timeout=setTimeout(()=>{cancelAnimationFrame(frame);resolve()},50)
      frame=requestAnimationFrame(()=>{
        clearTimeout(timeout)
        setTimeout(resolve,0)
      })
    })
  }
}

// Scoped to one immutable comparison snapshot. Large requirements can have
// thousands of source anchors; index them once and visit only the visible
// source lines on subsequent scroll frames.
export function createTraceSourceIndex(lookup,{onStart,onReady,onError,
  yieldControl=createTraceYield()}={}){
  const indexes=new WeakMap(), targetIndexes=new WeakMap(), windows=new WeakMap(), artifactGroups=new WeakMap(),
    heavyReferences=new WeakMap(),
    pending=new WeakSet(), failed=new WeakSet(), largeTargets=new WeakMap()
  // A selection may visit thousands of roots in the same immutable snapshot.
  // Bound the strong interval indexes retained across those visits.
  const recentWindows=new Map()
  let disposed=false, pendingCount=0, hasError=false, heavyPending=0, densePending=0
  function needsTargetIndex(targets){
    if(targets.length>256)return true
    if(largeTargets.has(targets))return largeTargets.get(targets)
    // A single destination can carry many references. Bound that case too,
    // before the synchronous drawing path attempts to traverse them.
    let count=0
    for(const target of targets){
      count+=drawingRefs(target).length
      if(count>256)break
    }
    const large=count>256
    largeTargets.set(targets,large)
    return large
  }
  function add(byArtifact,ids,ordinal){
    const anchor=lookup(ids[ordinal]),span=anchor?.snapshot?.span
    if(!anchor?.valid||!span)return
    if(!byArtifact.has(anchor.artifact))byArtifact.set(anchor.artifact,[])
    byArtifact.get(anchor.artifact).push({anchor,ordinal,start:span.startLine,end:lastSpanLine(span)})
  }
  function finish(ids,byArtifact){
    const index=new Map([...byArtifact].map(([id,rows])=>[id,createIntervalWindow(rows)]))
    indexes.set(ids,index)
    return index
  }
  async function prepare(ids){
    const byArtifact=new Map()
    await yieldControl()
    for(let first=0;first<ids.length;first+=2048){
      if(disposed)return
      for(let i=first;i<Math.min(first+2048,ids.length);i++)add(byArtifact,ids,i)
      await yieldControl()
    }
    if(disposed)return
    const index=new Map()
    let artifacts=0
    for(const [id,rows] of byArtifact){
      index.set(id,await createIntervalWindowCooperatively(rows,yieldControl,()=>disposed))
      // Many small artifacts otherwise drain as microtasks without giving
      // input or painting a chance to run.
      if(++artifacts%128===0){await yieldControl();if(disposed)return}
    }
    if(disposed)return
    indexes.set(ids,index);pending.delete(ids);pendingCount--;onReady?.(pendingCount)
  }
  async function prepareTargets(targets){
    const index=new Map()
    let work=0
    await yieldControl()
    for(const target of targets){
      if(disposed)return
      const refsByOwner=new Map()
      for(const ref of drawingRefs(target)){
        const id=ref.node?.id
        if(id){
          if(!refsByOwner.has(id))refsByOwner.set(id,new Map())
          // Drawing groups by trace ID and review state. Repeated references
          // to that same trace do not create additional visual endpoints.
          const key=JSON.stringify([ref.t?.id,ref.t?.reviewState])
          if(!refsByOwner.get(id).has(key))refsByOwner.get(id).set(key,ref)
        }
        if(++work>=2048){work=0;await yieldControl();if(disposed)return}
      }
      for(const [id,refs] of refsByOwner){
        if(!index.has(id))index.set(id,[])
        index.get(id).push({anchor:target.anchor,refs:[...refs.values()]})
        if(++work>=2048){work=0;await yieldControl();if(disposed)return}
      }
      if(++work>=2048){work=0;await yieldControl()}
    }
    if(disposed)return
    targetIndexes.set(targets,index);pending.delete(targets);pendingCount--;onReady?.(pendingCount)
  }
  // A snapshot's targets may span many files. Group once, then build each
  // selected root's window index from that file's targets only.
  function groupTargetsByArtifact(targets){
    let job=artifactGroups.get(targets)
    if(!job){
      job=(async()=>{
        const groups=new Map()
        await yieldControl()
        for(let ordinal=0;ordinal<targets.length;ordinal++){
          if(disposed)return groups
          const target=targets[ordinal], anchor=target.anchor, span=anchor?.snapshot?.span
          if(span){
            if(!groups.has(anchor.artifact))groups.set(anchor.artifact,[])
            groups.get(anchor.artifact).push({target,span,ordinal})
          }
          if(ordinal%2048===2047)await yieldControl()
        }
        return groups
      })()
      artifactGroups.set(targets,job)
      void job.catch(()=>{if(artifactGroups.get(targets)===job)artifactGroups.delete(targets)})
    }
    return job
  }
  function start(key,build){
    if(pending.has(key)||failed.has(key))return
    pending.add(key);pendingCount++;onStart?.(pendingCount)
    void build(key).catch(error=>{
      if(disposed||key.cancelled)return
      pending.delete(key);failed.add(key);pendingCount--;hasError=true;onError?.(error,pendingCount)
    })
  }
  function resolve(owner,artifact,window){
    if(disposed)return []
    const ids=owner.sourceAnchors||[]
    if(!window||!artifact||ids.length<=256)return ids.map(id=>lookup(id))
    let index=indexes.get(ids)
    if(!index){
      if(onReady){
        start(ids,prepare)
        return []
      }
      const byArtifact=new Map()
      for(let ordinal=0;ordinal<ids.length;ordinal++)add(byArtifact,ids,ordinal)
      index=finish(ids,byArtifact)
    }
    const intervals=index.get(artifact)
    return intervals?(function*(){
      for(const row of intervals.iterate(window.first,window.last))yield row.anchor
    })():[]
  }
  resolve.targets=(targets,owner)=>{
    if(disposed)return []
    if(!onReady||!needsTargetIndex(targets))return directTargets(targets,owner)
    const index=targetIndexes.get(targets)
    if(index)return index.get(owner)||[]
    start(targets,prepareTargets)
    return []
  }
  resolve.windowTargets=(targets,artifact,window,root,includeProposed=false)=>{
    if(disposed)return []
    if(!window||!onReady||!needsTargetIndex(targets))return windowTargets(targets,artifact,window)
    let artifacts=windows.get(targets)
    if(!artifacts){artifacts=new Map();windows.set(targets,artifacts)}
    let roots=artifacts.get(artifact)
    if(!roots){roots=new Map();artifacts.set(artifact,roots)}
    // The spatial index depends on the immutable target snapshot and artifact,
    // not the selected requirement. Reuse it across root selections and
    // review-state filters. Filtering is restricted to viewport intersections.
    const rootKey='spatial'
    let entry=roots.get(rootKey)
    if(!entry){entry={index:null,cancelled:false};roots.set(rootKey,entry)}
    recentWindows.delete(entry)
    recentWindows.set(entry,()=>{
      entry.cancelled=true
      roots.delete(rootKey)
      if(!roots.size)artifacts.delete(artifact)
      if(pending.has(entry)){pending.delete(entry);pendingCount--}
    })
    while(recentWindows.size>8){
      const oldest=recentWindows.keys().next().value
      recentWindows.get(oldest)();recentWindows.delete(oldest)
    }
    if(entry.index)return visibleTargets(entry,window,root,includeProposed)
    start(entry,async()=>{
      const rows=[]
      let work=0
      await yieldControl()
      if(disposed||entry.cancelled)return
      const groups=await groupTargetsByArtifact(targets)
      for(const {target,span,ordinal} of groups.get(artifact)||[]){
        if(disposed||entry.cancelled)return
        rows.push({target,ordinal,start:span.startLine,end:lastSpanLine(span)})
        if(++work>=2048){work=0;await yieldControl();if(disposed||entry.cancelled)return}
      }
      entry.index=await createIntervalWindowCooperatively(rows,yieldControl,()=>disposed||entry.cancelled)
      if(disposed||entry.cancelled)return
      pending.delete(entry);pendingCount--;onReady?.(pendingCount)
    })
    return []
  }
  function* visibleTargets(entry,window,root,includeProposed){
    // Cache ancestry per selected root, bounded independently of the number
    // of targets. Never inspect references belonging to off-screen targets.
    const memberships=entry.memberships??=new Map()
    const key=root??null
    let membership=memberships.get(key)
    if(!membership)membership=new Map(root?[[root,true]]:[])
    memberships.delete(key);memberships.set(key,membership)
    while(memberships.size>8)memberships.delete(memberships.keys().next().value)
    function belongs(id){
      const path=new Set()
      while(id&&!membership.has(id)&&!path.has(id)){path.add(id);id=lookup(id)?.parent}
      const found=membership.get(id)===true
      for(const part of path)membership.set(part,found)
      if(membership.size>8192){
        // Retain the root; ancestry can be recomputed safely after eviction.
        for(const part of membership.keys()){
          if(part!==root)membership.delete(part)
          if(membership.size<=4096)break
        }
      }
      return found
    }
    function addReference(ref,out,seen){
      const state=ref.t?.reviewState
      if((state==='approved'||includeProposed&&state==='proposed')&&(!root||belongs(ref.node?.id))){
        const key=JSON.stringify([ref.node?.id,ref.t?.id,state])
        if(!seen.has(key)){seen.add(key);out.push(ref)}
      }
    }
    const dense=entry.dense??=new Map(), denseKey=JSON.stringify([root??null,includeProposed])
    const existing=dense.get(denseKey)
    if(existing?.index){
      for(const row of existing.index.iterate(window.first,window.last))yield row.target
      return
    }
    if(existing)return
    let examined=0,referenceWork=0
    for(const {target} of entry.index.iterate(window.first,window.last)){
      // Many overlapping ranges can make even a viewport query expensive.
      // Build a root-specific index only for this dense case, off the frame.
      if(++examined>512||referenceWork>=2048){
        if(!existing&&densePending<4){
          const job={index:null};dense.set(denseKey,job);densePending++
          while(dense.size>8)dense.delete(dense.keys().next().value)
          start(job,async()=>{
            try{
              const rows=[];let work=0
              await yieldControl()
              for(const row of entry.index.iterate(-Infinity,Infinity)){
                if(disposed)return
                const refs=[],seen=new Set()
                for(const ref of drawingRefs(row.target)){
                  addReference(ref,refs,seen)
                  if(++work>=2048){work=0;await yieldControl();if(disposed)return}
                }
                if(refs.length)rows.push({target:{anchor:row.target.anchor,refs},ordinal:row.ordinal,
                  start:row.start,end:row.end})
                if(++work>=2048){work=0;await yieldControl()}
              }
              job.index=await createIntervalWindowCooperatively(rows,yieldControl,()=>disposed)
              if(disposed)return
              pending.delete(job);pendingCount--;onReady?.(pendingCount)
            }finally{densePending--}
          })
        }
        return
      }
      const input=drawingRefs(target)
      let refs=[]
      if(input.length>2048){
        // A single visible line may have an enormous number of links. Filter
        // cooperatively instead of blocking a scroll frame on that one line.
        let cache=heavyReferences.get(target)
        if(!cache){cache=new Map();heavyReferences.set(target,cache)}
        const cacheKey=JSON.stringify([root??null,includeProposed])
        let job=cache.get(cacheKey)
        if(!job&&heavyPending<4){
          job={refs:null};cache.set(cacheKey,job)
          while(cache.size>8)cache.delete(cache.keys().next().value)
          heavyPending++
          start(job,async()=>{
            try{
              const out=[],seen=new Set()
              for(let i=0;i<input.length;i++){
                if(disposed)return
                addReference(input[i],out,seen)
                if(i%2048===2047)await yieldControl()
              }
              if(disposed)return
              job.refs=out;pending.delete(job);pendingCount--;onReady?.(pendingCount)
            }finally{heavyPending--}
          })
        }
        if(!job?.refs)continue
        refs=job.refs
      }else{
        // Several moderately dense lines can be as expensive as one huge
        // line. Switch to the cooperative index after a bounded frame budget.
        referenceWork+=input.length
        const seen=new Set()
        for(const ref of input)addReference(ref,refs,seen)
      }
      if(refs.length)yield {anchor:target.anchor,refs}
    }
  }
  resolve.dispose=()=>{disposed=true;recentWindows.clear()}
  resolve.state=()=>({pending:pendingCount,error:hasError})
  return resolve
}

// Direct links are the normal comparison view. Index by owner once so a
// visible line shared by many requirements cannot force a scan of all links
// on every scroll. The input array belongs to a fixed impact snapshot.
function directTargets(targets,owner){
  if(targets.length<=256)return targets
  let index=directTargetIndexes.get(targets)
  if(!index){
    index=new Map()
    for(const target of targets){
      const refsByOwner=new Map()
      for(const ref of drawingRefs(target)){
        const id=ref.node?.id
        if(!id)continue
        if(!refsByOwner.has(id))refsByOwner.set(id,[])
        refsByOwner.get(id).push(ref)
      }
      for(const [id,refs] of refsByOwner){
        if(!index.has(id))index.set(id,[])
        index.get(id).push({anchor:target.anchor,refs})
      }
    }
    directTargetIndexes.set(targets,index)
  }
  return index.get(owner)||[]
}

// A trace connects a requirement to a set of implementation ranges.
// The contract does not establish a pairwise mapping between source anchors.
export function groupTraceEndpoints(edges){
  const groups=new Map()
  for(const edge of edges){
    const key=[edge.owner,edge.trace,edge.state].join('|')
    if(!groups.has(key))groups.set(key,{sources:new Map(),destinations:new Map()})
    const group=groups.get(key)
    group.sources.set(edge.source.id,edge.source)
    group.destinations.set(edge.dest.id,edge.dest)
  }
  return [...groups.values()]
}

// Resolve each trace as endpoint sets, avoiding a source × destination product.
// The overlay shows direct links by default. Child links remain available in
// the related-range list and must not appear to be direct parent connections.
export function traceEndpointGroups(impact,requirement,lookup,options={}){
  const {artifact,onlyAnchor,includeProposed=false,directOnly=true,acceptSource=()=>true,acceptDest=()=>true,destinationWindow,
    sourceArtifact,sourceWindow,sourceIndex,selectedTraces}=options
  const groups=new Map(), sourcesByOwner=new Map(), belongs=new Map([[requirement.id,true]])
  let sourceCount=0,destCount=0,work=0
  // A line can contain thousands of horizontally off-screen anchors. Bound
  // geometry and ownership checks even when none yield a drawable group.
  const workLimit=4096
  const partial=()=>({groups:[...groups.values()],overflow:true})
  function inSubtree(id){
    const path=new Set()
    while(id&&!belongs.has(id)&&!path.has(id)){path.add(id);id=lookup(id)?.parent}
    const result=belongs.get(id)===true
    for(const part of path)belongs.set(part,result)
    return result
  }
  const targets=impact?.targets||[]
  const candidates=directOnly?(sourceIndex?.targets?sourceIndex.targets(targets,requirement.id):
    directTargets(targets,requirement.id)):targets
  const visibleTargets=sourceIndex?.windowTargets?sourceIndex.windowTargets(candidates,artifact,destinationWindow,directOnly?undefined:requirement.id,includeProposed||!!selectedTraces?.size):
    windowTargets(candidates,artifact,destinationWindow)
  for(const target of visibleTargets){
    if(++work>workLimit)return partial()
    const dest=target.anchor
    if(!dest?.valid||dest.artifact!==artifact||(onlyAnchor&&dest.id!==onlyAnchor))continue
    let destVisible
    for(const {t,node} of drawingRefs(target)){
      if(++work>workLimit)return partial()
      if(directOnly&&node?.id!==requirement.id)continue
      if(selectedTraces?.size&&!selectedTraces.has(t.id))continue
      if(!inSubtree(node?.id)||t.reviewState!=='approved'&&!((includeProposed||selectedTraces?.size)&&t.reviewState==='proposed'))continue
      // Geometry reads can trigger layout. Check ownership and review state first,
      // and measure a shared destination at most once for this pass.
      destVisible??=acceptDest(dest)
      if(!destVisible)break
      const owner=node.id===requirement.id?requirement:lookup(node.id)
      if(!owner)continue
      if(!sourcesByOwner.has(owner.id)){
        const sources=[]
        const candidates=sourceIndex?sourceIndex(owner,sourceArtifact,sourceWindow):
          (function*(){for(const id of owner.sourceAnchors||[])yield lookup(id)})()
        for(const source of candidates){
          if(++work>workLimit)return partial()
          if(source?.valid&&acceptSource(source))sources.push(source)
          if(sources.length===9)break
        }
        sourcesByOwner.set(owner.id,sources)
      }
      const sources=sourcesByOwner.get(owner.id)
      if(!sources.length)continue
      const key=owner.id+'|'+t.id
      if(!groups.has(key)){
        // The overlay has three rails for both direct and selected child links.
        // Stop resolving additional groups once no rail can display them.
        if(groups.size>=3)return {groups:[...groups.values()],overflow:true}
        if(sourceCount>=8||destCount>=8)return {groups:[...groups.values()],overflow:true}
        const visible=sources.slice(0,8-sourceCount)
        groups.set(key,{owner:owner.id,trace:t.id,state:t.reviewState,sources:visible,destinations:[]})
        sourceCount+=visible.length
        if(visible.length<sources.length){
          groups.get(key).destinations.push(dest)
          return {groups:[...groups.values()],overflow:true}
        }
      }
      const group=groups.get(key)
      if(group.destinations.some(a=>a.id===dest.id))continue
      if(destCount>=8)return {groups:[...groups.values()],overflow:true}
      group.destinations.push(dest);destCount++
    }
  }
  return {groups:[...groups.values()],overflow:false}
}

// Pixel scrolling often leaves the same source rows visible. Resolve the
// relationship set once per pair of visible line windows, then redraw its
// endpoints at their current pixel positions.
export function createTraceResolutionCache(maxWindows=32){
  const windows=new Map()
  return {
    get(windowKey,resolve){
      if(windows.has(windowKey)){
        const value=windows.get(windowKey)
        windows.delete(windowKey);windows.set(windowKey,value)
        return value
      }
      const value=resolve()
      if(maxWindows<1)return value
      windows.set(windowKey,value)
      while(windows.size>maxWindows)windows.delete(windows.keys().next().value)
      return value
    },
    clear(){windows.clear()}
  }
}

// Cache immutable server pages by their full snapshot-qualified URL. Pixel
// movement can change endpoint visibility without changing the source window.
export function createTracePageCache({maxEntries=48,maxBytes=2*1024*1024}={}){
  const pages=new Map()
  let bytes=0
  return {
    get(key){
      const entry=pages.get(key)
      if(!entry)return undefined
      pages.delete(key);pages.set(key,entry)
      return entry.value
    },
    set(key,value,serializedLength){
      const prior=pages.get(key)
      if(prior){bytes-=prior.bytes;pages.delete(key)}
      // Conservative UTF-16 storage estimate; oversized pages are never retained.
      // The HTTP caller already has the response text length. Avoid walking
      // and serializing the parsed page again on the interaction thread.
      const size=2*(key.length+(serializedLength??JSON.stringify(value).length))
      if(size>maxBytes||maxEntries<1)return
      pages.set(key,{value,bytes:size});bytes+=size
      while(pages.size>maxEntries||bytes>maxBytes){
        const oldest=pages.keys().next().value
        bytes-=pages.get(oldest).bytes;pages.delete(oldest)
      }
    },
    clear(){pages.clear();bytes=0}
  }
}
function windowTargets(targets,artifact,window){
  if(!window)return targets
  if(targets.length<=256)return targets.filter(({anchor})=>{
    const span=anchor?.snapshot?.span
    return anchor?.artifact===artifact&&span&&span.startLine<=window.last&&lastSpanLine(span)>=window.first
  })
  let index=targetIndexes.get(targets)
  if(!index){
    index=new Map()
    for(let i=0;i<targets.length;i++){
      const target=targets[i],span=target.anchor?.snapshot?.span
      if(!span)continue
      const id=target.anchor.artifact
      if(!index.has(id))index.set(id,[])
      index.get(id).push({target,ordinal:i,start:span.startLine,end:lastSpanLine(span)})
    }
    for(const [id,rows] of index)index.set(id,createIntervalWindow(rows))
    targetIndexes.set(targets,index)
  }
  const intervals=index.get(artifact)
  return (function*(){
    if(!intervals)return
    for(const row of intervals.iterate(window.first,window.last))yield row.target
  })()
}

export function traceEdges(impact, requirement, lookup, options={}, limit=8){
  const {artifact,onlyAnchor,includeProposed=false,acceptSource=()=>true,acceptDest=()=>true,destinationWindow}=options
  const edges=[], seen=new Set(), sourcesByOwner=new Map(), belongs=new Map([[requirement.id,true]])
  function inSubtree(id){
    const path=new Set()
    while(id&&!belongs.has(id)&&!path.has(id)){path.add(id);id=lookup(id)?.parent}
    const result=belongs.get(id)===true
    for(const part of path)belongs.set(part,result)
    return result
  }
  if(!artifact||!impact)return edges
  for(const target of windowTargets(impact.targets||[],artifact,destinationWindow)){
    const dest=target.anchor
    if(!dest?.valid||dest.artifact!==artifact||(onlyAnchor&&dest.id!==onlyAnchor)||!acceptDest(dest))continue
    for(const {t,node} of drawingRefs(target)){
      if(!inSubtree(node?.id))continue
      if(t.reviewState!=='approved'&&!(includeProposed&&t.reviewState==='proposed'))continue
      const owner=node.id===requirement.id?requirement:lookup(node.id)
      if(!owner)continue
      if(!sourcesByOwner.has(owner.id))sourcesByOwner.set(owner.id,(owner.sourceAnchors||[])
        .map(id=>lookup(id)).filter(source=>source?.valid&&acceptSource(source)))
      for(const source of sourcesByOwner.get(owner.id)){
        const key=source.id+'|'+dest.id+'|'+owner.id
        if(seen.has(key))continue
        seen.add(key)
        edges.push({source,dest,owner:owner.id,trace:t.id,state:t.reviewState})
        if(edges.length>=limit)return edges
      }
    }
  }
  return edges
}

// Find visible source lines with logarithmic geometry reads on mounted rows.
// Geometry is valid for one drawing pass. Reuse row measurements across
// visibility searches and endpoint resolution during that pass only.
export function createRowGeometry(){
  const rects=new WeakMap()
  return row=>{
    if(!rects.has(row))rects.set(row,row.getBoundingClientRect())
    return rects.get(row)
  }
}

// Route traces along the pane boundaries. Text ranges supply the vertical
// coordinates, while the gutter supplies the horizontal coordinates.
export function traceGutterGeometry(sources,destinations,a,b,stacked,side,lane=0,laneCount=1){
  if(!sources.length||!destinations.length)return null
  const sourceX=stacked?a.right-2:side?a.right-2:a.left+2
  const destX=stacked?b.right-2:side?b.left+2:b.right-2
  if(!stacked&&(side?destX<sourceX:sourceX<destX))return null
  // Each trace gets its own rail so unrelated groups cannot appear connected.
  const slot=Math.max(0,Math.min(lane,laneCount-1))
  const rail=stacked?Math.min(sourceX,destX)-slot*5:
    sourceX+(destX-sourceX)*(slot+1)/(laneCount+1)
  const ys=[...sources,...destinations].map(p=>p.y)
  const paths=[
    ...sources.map(p=>'M'+sourceX+' '+p.y+' H'+rail),
    ...destinations.map(p=>'M'+rail+' '+p.y+' H'+destX),
    'M'+rail+' '+Math.min(...ys)+' V'+Math.max(...ys)
  ]
  return {paths,endpoints:[...sources.map(p=>[sourceX,p.y]),...destinations.map(p=>[destX,p.y])]}
}

// Rows are mounted in source order. Index once per mounted window so repeated
// endpoint checks do not rescan every row for each artifact and anchor.
export function groupSourceRows(rows){
  const groups=new Map()
  for(const row of rows){
    const id=row.dataset.sourceArtifact
    if(!groups.has(id))groups.set(id,[])
    groups.get(id).push(row)
  }
  return groups
}

// Mounted source windows own their DOM rows. Rebuild only when the window or
// its fold visibility changes, not on every scroll event.
export function createSourceRowCache(){
  const windows=new WeakMap()
  return {
    get(source,element){
      let entry=windows.get(source)
      if(!entry){
        const rows=[...element.querySelectorAll('[data-source-line]:not(.sv-fold-hidden)')]
        entry={rows,groups:groupSourceRows(rows)}
        windows.set(source,entry)
      }
      return entry
    },
    invalidate(source){if(source)windows.delete(source)}
  }
}

// Sticky paging controls cover source rows as they scroll beneath the toolbar.
export function sourceViewportBounds(bounds,header){
  if(!header||header.top>bounds.top+1||header.bottom<=bounds.top)return bounds
  const top=Math.min(bounds.bottom,header.bottom)
  return {left:bounds.left,right:bounds.right,top,bottom:bounds.bottom,
    width:bounds.width,height:Math.max(0,bounds.bottom-top)}
}

function viewportIndices(rows,bounds,measure){
  if(!rows.length||!bounds.width||!bounds.height)return null
  let lo=0,hi=rows.length
  while(lo<hi){const mid=(lo+hi)>>>1;if(measure(rows[mid]).bottom<=bounds.top)lo=mid+1;else hi=mid}
  const first=lo
  hi=rows.length
  while(lo<hi){const mid=(lo+hi)>>>1;if(measure(rows[mid]).top<bounds.bottom)lo=mid+1;else hi=mid}
  if(first>=lo)return null
  return {first,end:lo}
}

export function visibleSourceLines(rows,bounds,measure=row=>row.getBoundingClientRect(),trackWrapped=false,trackClipped=false){
  const indices=viewportIndices(rows,bounds,measure)
  if(!indices)return null
  return lineBounds(rows,indices.first,indices.end-1,bounds,measure,trackWrapped,trackClipped)
}

function lineBounds(rows,first,last,bounds,measure,trackWrapped,trackClipped){
  const window={first:Number(rows[first].dataset.sourceLine),last:Number(rows[last].dataset.sourceLine)}
  if(trackWrapped){
    // An anchor can enter or leave the viewport while its source row still
    // intersects it, including wrapped Markdown and partially clipped RTL.
    const clips=[]
    for(const index of first===last?[first]:[first,last]){
      const row=rows[index]
      if(!trackClipped&&!row.matches?.('.raw'))continue
      const rect=measure(row)
      const top=Math.max(0,bounds.top-rect.top),bottom=Math.max(0,rect.bottom-bounds.bottom)
      if(top||bottom)clips.push([Number(row.dataset.sourceLine),top,bottom])
    }
    if(clips.length)window.clips=clips
  }
  return window
}

// Mounted source rows are ordered by line and vertical position. Seek the
// intersection of the anchor and viewport before inspecting individual rows.
export function* visibleSpanElements(rows,span,bounds,measure=row=>row.getBoundingClientRect()){
  if(!bounds.width||!bounds.height)return
  let lo=0,hi=rows.length
  while(lo<hi){
    const mid=(lo+hi)>>>1
    if(Number(rows[mid].dataset.sourceLine)<span.startLine||measure(rows[mid]).bottom<=bounds.top)lo=mid+1
    else hi=mid
  }
  for(let i=lo;i<rows.length;i++){
    const row=rows[i], line=Number(row.dataset.sourceLine)
    if(line>lastSpanLine(span))break
    if(line<span.startLine)continue
    const r=measure(row), top=Math.max(r.top,bounds.top), bottom=Math.min(r.bottom,bounds.bottom)
    if(top>=bounds.bottom)break
    if(bottom>top)yield row
  }
}

export function visibleSpanRow(rows,span,bounds,measure=row=>row.getBoundingClientRect()){
  const row=visibleSpanElements(rows,span,bounds,measure).next().value
  if(!row)return null
  const r=measure(row)
  return {y:(Math.max(r.top,bounds.top)+Math.min(r.bottom,bounds.bottom))/2}
}

// The server accepts at most 192 lines per endpoint window. Avoid materializing
// every visible row or reading geometry for the rest of a large source file.
export function visibleLineWindow(rows,first,last,bounds,limit=192,trackWrapped=false,trackClipped=false){
  if(!rows.length||limit<1)return null
  const measure=createRowGeometry()
  const indices=viewportIndices(rows,bounds,measure)
  if(!indices)return null
  // Search actual line numbers: folded sections leave gaps in the DOM.
  const line=i=>Number(rows[i].dataset.sourceLine)
  function lowerBound(lo,hi,target){
    while(lo<hi){
      const mid=(lo+hi)>>>1
      if(line(mid)<target)lo=mid+1
      else hi=mid
    }
    return lo
  }
  function visible(i){
    const rect=measure(rows[i])
    return Math.min(rect.bottom,bounds.bottom)>Math.max(rect.top,bounds.top)
  }
  let left=lowerBound(indices.first,indices.end,first)
  while(left<indices.end&&line(left)<=last&&!visible(left))left++
  if(left===indices.end||line(left)>last)return null
  const start=line(left)
  let right=lowerBound(left,indices.end,Math.min(last+1,start+limit))-1
  while(right>left&&!visible(right))right--
  return lineBounds(rows,left,right,bounds,measure,trackWrapped,trackClipped)
}

// Source columns count Unicode code points. DOM Range offsets count UTF-16
// units, so convert only the text nodes intersecting the selected span.
export function textSlice(text,start,first,last){
  if(start>=last)return null
  // BMP source columns already match DOM UTF-16 offsets. Avoid walking every
  // character of long RTL lines for each visible trace endpoint.
  if(!/[\uD800-\uDBFF]/.test(text)){
    const from=Math.max(0,first-start),to=Math.min(text.length,last-start)
    return from<to?{from,to}:null
  }
  let column=start, from=-1, to=-1, offset=0
  for(const ch of text){
    if(column>=first&&column<last){
      if(from<0)from=offset
      to=offset+ch.length
    }
    offset+=ch.length;column++
    if(column>=last)break
  }
  return from<0?null:{from,to}
}

// Sparse code-point to UTF-16 checkpoints for long mixed-Unicode text nodes.
// DOM Range offsets use UTF-16 while source columns use code points.
export function createTextColumnIndex(text){
  return sourceColumns(text)
}

const nodeColumns=new WeakMap()
const rowTextIndexes=new WeakMap()
// These characters preserve logical left-to-right order in an unwrapped
// LTR code row. Keep bidi controls, RTL scripts and combining marks out of
// the binary-search path. Japanese RTL comments are common in source files.
export function isMonotoneCodeText(text){
  return /^[\x09\x20-\x7e\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}\u3000-\u303f\uff01-\uff60]*$/u.test(text)
}
export function invalidateSourceRange(row){
  const entry=rowTextIndexes.get(row)
  if(!entry)return false
  entry.observer.disconnect()
  return rowTextIndexes.delete(row)
}

// Selection and highlight classes do not alter source coordinates. Only
// structural classes used by the text index require rebuilding it.
function affectsRowTextIndex(change,row){
  if(change.type!=='attributes')return true
  if(change.attributeName==='data-source-start')return true
  if(change.attributeName!=='class')return false
  const old=new Set((change.oldValue||'').split(/\s+/))
  const relevant=change.target===row?['row','raw']:['num']
  return relevant.some(name=>old.has(name)!==change.target.classList.contains(name))
}

function cachedRowTextIndex(row){
  const entry=rowTextIndexes.get(row)
  // takeRecords also catches edits made earlier in the current task, before
  // the observer callback runs. No full-line textContent copy is needed.
  if(entry?.observer.takeRecords().some(change=>affectsRowTextIndex(change,row))){
    invalidateSourceRange(row);return null
  }
  return entry
}

function rowTextIndex(row){
  const cached=cachedRowTextIndex(row)
  if(cached)return cached.nodes
  const nodes=[], mapped=[...row.querySelectorAll('[data-source-start]')]
  for(const group of mapped.length?mapped:[row]){
    const walker=document.createTreeWalker(group,NodeFilter.SHOW_TEXT)
    let node, column=mapped.length?Number(group.dataset.sourceStart):0
    while((node=walker.nextNode())){
      if(node.parentElement?.closest('.num,button'))continue
      const index=columnsFor(node)
      let length=index?index.length:node.data.length
      if(!index&&/[\uD800-\uDBFF]/.test(node.data)){length=0;for(const _ of node.data)length++}
      if(length)nodes.push({node,start:column,end:column+length,index})
      column+=length
    }
  }
  const observer=new MutationObserver(changes=>{
    if(changes.some(change=>affectsRowTextIndex(change,row)))invalidateSourceRange(row)
  })
  observer.observe(row,{subtree:true,childList:true,characterData:true,attributes:true,
    attributeFilter:['data-source-start','class'],attributeOldValue:true})
  // Syntax-highlighted generated lines can contain thousands of inline nodes.
  // Only seek horizontally for unwrapped LTR code without bidi controls.
  const horizontal=nodes.length>128&&row.classList?.contains('row')&&
    getComputedStyle(row).whiteSpace==='pre'&&getComputedStyle(row).direction==='ltr'&&
    nodes.every(({node})=>isMonotoneCodeText(node.data))
  rowTextIndexes.set(row,{nodes,observer,horizontal})
  return nodes
}

// Resolve a DOM caret using the same source coordinates as trace painting.
// The node map is built once per mounted row and invalidated with its text index.
export function sourceColumnForTextNode(row,node,offset){
  const nodes=rowTextIndex(row), entry=rowTextIndexes.get(row)
  if(!entry.byNode){
    entry.byNode=new WeakMap()
    let end=0
    for(const item of nodes){entry.byNode.set(item.node,item);end=Math.max(end,item.end)}
    entry.end=end
  }
  const item=entry.byNode.get(node)
  if(!item)return null
  const at=item.index?item.index.columnAt(offset):item.end-item.start===node.data.length?
    Math.max(0,Math.min(node.data.length,offset)):textColumnLength(node.data,offset)
  return {column:item.start+at+1,length:entry.end}
}

function textColumnLength(text,offset){
  let length=0,position=0
  for(const ch of text){
    if(position+ch.length>offset)break
    position+=ch.length;length++
  }
  return length
}

function nodeBounds(node){
  const range=document.createRange()
  range.selectNodeContents(node)
  return range.getBoundingClientRect()
}

// Valid only for one drawing pass. Several anchors on a generated line can
// seek the same highlighted tokens while resolving their visible endpoints.
export function createTextGeometry(){
  const bounds=new WeakMap()
  return node=>{
    if(!bounds.has(node))bounds.set(node,nodeBounds(node))
    return bounds.get(node)
  }
}

function columnsFor(node){
  if(node.data.length<=512)return null
  let entry=nodeColumns.get(node)
  if(!entry||entry.text!==node.data){
    const text=node.data
    const index=/[\uD800-\uDBFF]/.test(text)?createTextColumnIndex(text):null
    entry={text,index}
    nodeColumns.set(node,entry)
  }
  return entry.index
}

function rangeRects(node,from,to){
  const range=document.createRange()
  range.setStart(node,from);range.setEnd(node,to)
  return range.getClientRects()
}

export function sourceRangePoint(row,span,bounds,side,measureNode=nodeBounds,fragments=null){
  const line=Number(row.dataset.sourceLine), first=line===span.startLine?span.startColumn-1:0
  const last=line===span.endLine?span.endColumn-1:Infinity
  const nodes=rowTextIndex(row)
  const horizontal=rowTextIndexes.get(row)?.horizontal
  let lo=0,hi=nodes.length,best=null
  while(lo<hi){const mid=(lo+hi)>>>1;if(nodes[mid].end<=first)lo=mid+1;else hi=mid}
  let stop=nodes.length
  if(horizontal&&lo<nodes.length){
    // Inline nodes on this line follow their visual order. Skip off-screen
    // tokens with logarithmic geometry reads before checking visible tokens.
    hi=nodes.length
    while(lo<hi){const mid=(lo+hi)>>>1;if(nodes[mid].start<last)lo=mid+1;else hi=mid}
    stop=lo
    lo=0;hi=stop
    if(side==='right'){
      // Locate the rightmost visible token, then inspect backwards. A long
      // generated line can contain thousands of syntax-highlighted nodes.
      while(lo<hi){
        const mid=(lo+hi)>>>1
        if(measureNode(nodes[mid].node).left<bounds.right)lo=mid+1
        else hi=mid
      }
      stop=lo
      lo=0
    }else{
      while(lo<hi){
        const mid=(lo+hi)>>>1
        if(measureNode(nodes[mid].node).right<=bounds.left)lo=mid+1
        else hi=mid
      }
    }
  }
  const reverse=horizontal&&side==='right'
  for(let i=reverse?stop-1:lo;reverse?i>=0:i<stop;i+=reverse?-1:1){
    const {node,start,index}=nodes[i]
    if(start>=last||nodes[i].end<=first){
      if(reverse&&nodes[i].end<=first||!reverse&&start>=last)break
      continue
    }
    if(horizontal&&(reverse?measureNode(node).right<=bounds.left:measureNode(node).left>=bounds.right))break
    const slice=index?index.slice(start,first,last):textSlice(node.data,start,first,last)
    if(!slice)continue
    const rects=fragments?fragments(node,slice.from,slice.to,rangeRects):rangeRects(node,slice.from,slice.to)
    for(const r of rects){
      const left=Math.max(r.left,bounds.left),right=Math.min(r.right,bounds.right)
      const top=Math.max(r.top,bounds.top),bottom=Math.min(r.bottom,bounds.bottom)
      if(right>left&&bottom>top&&(!best||(side==='right'?right>best.right:left<best.left)))best={left,right,top,bottom}
    }
    // Horizontal ASCII tokens are in visual order. Once an endpoint is
    // found, the remaining tokens cannot improve that endpoint.
    if(horizontal&&best)break
  }
  return best?{x:side==='right'?best.right:best.left,y:(best.top+best.bottom)/2}:null
}
