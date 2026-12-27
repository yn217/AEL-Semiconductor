import {visibleSpanElements,sourceRangePoint,invalidateSourceRange,visibleSourceLines,sourceViewportBounds,createRowGeometry,createTextGeometry,createTraceResolutionCache,groupTraceEndpoints,groupSourceRows,traceGutterGeometry} from './trace-edges.mjs'
import {clipTraceViewport} from './trace-viewport.mjs'
export function traceFrameKey(epoch,stacked,height,rects,panes){
  return [epoch,stacked,height,...rects.flatMap(r=>[r.left,r.top,r.width,r.height]),
    ...panes.flatMap(p=>[p.scrollLeft,p.scrollTop,p.scrollWidth,p.scrollHeight])].join('/')
}
// Draw registered RTL relationships individually. Other comparisons use
// a shared trunk to indicate the selection as a whole.
export function compareConnectorGeometry(panel,code,button,row,height){
  const topA=Math.max(button.top,panel.top,0), bottomA=Math.min(button.bottom,panel.bottom,height)
  const topB=Math.max(row.top,code.top,panel.top,0), bottomB=Math.min(row.bottom,code.bottom,panel.bottom,height)
  if(bottomA<=topA||bottomB<=topB||button.right<=panel.left||button.left>=panel.right||
    row.right<=code.left||row.left>=code.right)return null
  return [button.left,(topA+bottomA)/2,code.left,(topB+bottomB)/2,
    Math.max(panel.left+2,Math.min(button.left,code.left)-6)]
}

// A pattern references a set of source spans as a whole. Keep their visible
// origins distinct while sharing the destination on the pattern card.
export function patternConnectorPaths(sources,target,a,b,stacked,side){
  const x1=side?a.right:a.left,x2=side?b.left:b.right
  if(!stacked&&(side?x2<=x1:x1<=x2))return []
  return sources.map((source,lane)=>{
    if(stacked){
      const gutter=Math.min(a.right,b.right)-3-lane*4,mid=(a.bottom+b.top)/2
      return b.top>a.top
        ? `M${source.x} ${source.y} H${gutter} V${mid} H${target.x} V${target.y}`
        : `M${source.x} ${source.y} H${gutter} V${target.y} H${target.x}`
    }
    const mid=(x1+x2)/2+(side?1:-1)*lane*4
    return `M${source.x} ${source.y} H${mid} V${target.y} H${target.x}`
  })
}

// Keep one extra candidate to preserve the overflow indication.
export function boundedPatternCandidates(candidates){
  const result=[]
  for(const candidate of candidates){
    result.push(candidate)
    if(result.length===257)break
  }
  return result
}
const connectorSelector='[data-linked], .cp.selected-cp, article.active'
export function sourceRowsChanged(change){
  if(change.type==='attributes'){
    if(['data-source-line','data-source-artifact'].includes(change.attributeName))return true
    return change.attributeName==='class'&&change.target.matches('[data-source-line]')&&
      /(^|\s)sv-fold-hidden(\s|$)/.test(change.oldValue||'')!==change.target.classList.contains('sv-fold-hidden')
  }
  if(change.type!=='childList')return false
  for(const nodes of [change.addedNodes,change.removedNodes])for(const node of nodes){
    if(node.nodeType===1&&(node.matches('[data-source-line]')||node.querySelector('[data-source-line]')))return true
  }
  return false
}
export function affectsConnectorRows(change){
  if(change.type==='attributes'){
    if(change.attributeName==='data-linked'||change.attributeName==='hidden')return true
    if(change.attributeName!=='class')return false
    const old=change.oldValue||''
    return change.target.matches('article.active, .cp.selected-cp')||
      /(^|\s)(active|selected-cp)(\s|$)/.test(old)
  }
  if(change.type!=='childList')return false
  // Text and syntax spans do not change the set of connector endpoints.
  for(const nodes of [change.addedNodes,change.removedNodes]){
    for(const node of nodes){
      if(node.nodeType===1&&(node.matches(connectorSelector)||node.querySelector(connectorSelector)))return true
    }
  }
  return false
}
export function setupLinkOverlay(){
  const workspace=document.getElementById('workspace')
  const button=document.getElementById('link-lines')
  const retry=document.createElement('button')
  retry.textContent='関連線を再試行'
  retry.hidden=true
  button.after(retry)
  retry.onclick=()=>window.dispatchEvent(new CustomEvent('sael:trace-retry'))
  const directionControls=document.createElement('span')
  directionControls.className='trace-direction-controls'
  directionControls.setAttribute('role','group')
  directionControls.setAttribute('aria-label','画面外の関連範囲')
  directionControls.hidden=true
  let directionSummary=null, directionKey=''
  const directions=[['rtl','above'],['rtl','below'],['source','above'],['source','below']]
  const otherStates=document.createElement('details'), otherTitle=document.createElement('summary')
  otherTitle.textContent='他の状態';otherStates.append(otherTitle)
  function directionButton(pane,direction,state,parent){
    const b=document.createElement('button')
    b.type='button';parent.append(b)
    b.onclick=()=>{
      const summary=directionSummary
      const selected=state?summary?.states?.[state]:summary
      const target=(pane==='source'?selected?.source:selected)?.[direction+'Target']
      if(target)window.dispatchEvent(new CustomEvent('sael:source-jump',{detail:{
        artifact:target.artifact,span:target.span,search:true,relatedIds:[target.owner]}}))
    }
    return b
  }
  const directionButtons=directions.map(([pane,direction])=>directionButton(pane,direction,null,directionControls))
  const stateNames={approved:'承認済み',proposed:'候補',stale:'失効'}
  const otherRows=new Map()
  for(const state of Object.keys(stateNames)){
    const row=document.createElement('div'), label=document.createElement('strong')
    label.textContent=stateNames[state];row.append(label)
    const buttons=directions.map(([pane,direction])=>directionButton(pane,direction,state,row))
    otherStates.append(row);otherRows.set(state,{row,buttons})
  }
  directionControls.append(otherStates)
  retry.after(directionControls)
  function updateDirections(summary=traceState?.edges?.offscreen||null){
    const key=JSON.stringify([enabled,summary])
    if(key===directionKey)return
    directionKey=key;directionSummary=summary
    const hasCounts=part=>!!(part&&(part.above||part.below||part.source?.above||part.source?.below))
    directionControls.hidden=!enabled||!summary||!(hasCounts(summary)||Object.values(summary.states||{}).some(hasCounts))
    for(const [index,[pane,direction]] of directions.entries()){
      const part=pane==='source'?summary?.source:summary
      const button=directionButtons[index], count=part?.[direction]||0
      const state=stateNames[summary?.state]||'承認済み'
      const name=pane==='source'?'仕様':'RTL'
      button.textContent=name+' '+(direction==='above'?'↑':'↓')+' '+state+' '+count
      button.title=name+'の'+(direction==='above'?'上':'下')+'にある最寄りの関連範囲へ移動'
      button.hidden=pane==='source'&&!summary?.source
      button.disabled=!count
    }
    let available=false
    for(const [state,{row,buttons}] of otherRows){
      const part=summary?.states?.[state]
      row.hidden=state===summary?.state||!part||!(part.above||part.below||part.source?.above||part.source?.below)
      if(!row.hidden)available=true
      for(const [i,[pane,direction]] of directions.entries()){
        const count=(pane==='source'?part?.source:part)?.[direction]||0
        const name=pane==='source'?'仕様':'RTL', arrow=direction==='above'?'↑':'↓'
        buttons[i].textContent=name+' '+arrow+' '+count
        buttons[i].title=stateNames[state]+' · '+name+'の'+(direction==='above'?'上':'下')+'の最寄り範囲へ移動'
        buttons[i].disabled=!count
      }
    }
    otherStates.hidden=!available
  }
  const panes=['spec','rtl','verification'].map(id=>document.getElementById(id))
  const ns='http://www.w3.org/2000/svg'
  const svg=document.createElementNS(ns,'svg')
  svg.classList.add('link-overlay')
  svg.setAttribute('aria-hidden','true')
  const path=document.createElementNS(ns,'path')
  const compareGroup=document.createElementNS(ns,'g')
  const overflow=document.createElementNS(ns,'text')
  overflow.classList.add('link-overflow')
  const comparePath=document.createElementNS(ns,'path')
  const compareDots=Array.from({length:2},()=>{
    const dot=document.createElementNS(ns,'circle')
    dot.setAttribute('r','2.5')
    return dot
  })
  compareGroup.append(comparePath,...compareDots)
  const comparePanel=document.getElementById('compare-patterns')
  const dots=Array.from({length:16},()=>{
    const dot=document.createElementNS(ns,'circle')
    dot.setAttribute('r','2.5')
    return dot
  })
  svg.append(path,...dots,overflow,compareGroup)
  svg.style.display='none'
  document.body.append(svg)
  let enabled=true, frame=0, lastGeometry='', compareVisible=false, compareGeometry='', indexPending=0, indexError=false
  let geometryEpoch=0,lastTraceFrame=''
  let hasOverflow=false,overflowGeometry=''
  function display(element,value){
    if(element.style.display!==value)element.style.display=value
  }
  function drawOverflow(value,a,b,stacked,side){
    setOverflow(value)
    display(overflow,value?'':'none')
    if(!value)return
    const x=stacked?Math.min(a.right,b.right)-14:(side?a.right+b.left:a.left+b.right)/2
    const y=stacked?(a.bottom+b.top)/2:Math.max(a.top,b.top)+14
    const anchor=stacked?'end':'middle',key=[x,y,anchor].join('/')
    if(key===overflowGeometry)return
    overflowGeometry=key
    overflow.textContent='…'
    overflow.setAttribute('x',x);overflow.setAttribute('y',y)
    overflow.setAttribute('text-anchor',anchor)
  }
  function setOverflow(value){
    if(hasOverflow===value)return
    hasOverflow=value
    window.dispatchEvent(new CustomEvent('sael:trace-overflow',{detail:value}))
  }
  let traceState=null
  let patternCard=null
  const sourceCache=new Map()
  const traceResolution=createTraceResolutionCache()
  const patternResolution=createTraceResolutionCache(16)
  function clearResolutions(){traceResolution.clear();patternResolution.clear()}
  function hide(overflowed=false){
    lastTraceFrame=''
    setOverflow(overflowed)
    display(path,'none')
    display(overflow,'none')
    const title=overflowed?'関連線の一部を省略しました。関連箇所一覧で確認できます。':
      indexPending?'関連線の索引を準備中':indexError?'関連線の索引を取得できませんでした':'表示中の関連範囲を線で結びます'
    if(button.title!==title)button.title=title
    for(const dot of dots)display(dot,'none')
    display(svg,compareVisible?'':'none')
    lastGeometry=''
  }
  function drawCompare(){
    const hideCompare=()=>{
      compareGroup.style.display='none'
      compareVisible=false;compareGeometry=''
    }
    if(!enabled||!comparePanel||comparePanel.hidden){hideCompare();return}
    const button=comparePanel.querySelector('[data-compare-cp][aria-pressed="true"]')
    const code=comparePanel.querySelector('.compare-sva-code')
    const row=code?.querySelector('.row.selected')
    if(!button||!row){hideCompare();return}
    const panel=comparePanel.getBoundingClientRect(), codeBox=code.getBoundingClientRect()
    const a=button.getBoundingClientRect(), b=row.getBoundingClientRect()
    const points=compareConnectorGeometry(panel,codeBox,a,b,innerHeight)
    if(!points){hideCompare();return}
    const [x1,y1,x2,y2,gutter]=points
    const geometry=[x1,y1,x2,y2,gutter].join(',')
    if(geometry!==compareGeometry){
      compareGeometry=geometry
      comparePath.setAttribute('d',`M${x1} ${y1} L${gutter} ${y1} V${y2} H${x2}`)
      for(const [i,x,y] of [[0,x1,y1],[1,x2,y2]]){
        compareDots[i].setAttribute('cx',x);compareDots[i].setAttribute('cy',y)
      }
    }
    compareVisible=true
    compareGroup.style.display=''
  }
  function schedule(){if(!frame)frame=requestAnimationFrame(draw)}
  function draw(){
    frame=0
    if(!document.documentElement.hasAttribute('data-render-metrics'))return drawFrame()
    const started=performance.now()
    try{return drawFrame()}
    finally{window.dispatchEvent(new CustomEvent('sael:render-phase',{
      detail:{phase:'link-overlay',ms:performance.now()-started}}))}
  }
  function drawFrame(){
    drawCompare()
    if(!enabled){updateDirections();hide();return}
    const left=panes[0], right=panes[1].hidden?panes[2]:panes[1]
    const viewport={left:0,top:0,right:innerWidth,bottom:innerHeight}
    const leftRect=left.getBoundingClientRect(), rightRect=right.getBoundingClientRect()
    const a=clipTraceViewport(leftRect,viewport), b=clipTraceViewport(rightRect,viewport)
    if(traceState?.rtl||traceState?.pattern){
      // Resize/scroll observers may schedule several frames for the same
      // mounted rows. Reuse the rendered connectors until geometry changes.
      const target=traceState.rtl?right:panes[2]
      const targetRect=target===right?rightRect:target.getBoundingClientRect()
      const bounds=target===right?b:clipTraceViewport(targetRect,viewport)
      const key=(traceState.rtl?'rtl/':'pattern/')+innerWidth+'/'+traceFrameKey(geometryEpoch,
        workspace.classList.contains('stacked'),innerHeight,[leftRect,targetRect],[left,target])
      if(key===lastTraceFrame)return
      lastTraceFrame=key
      if(!a.width||!a.height||!bounds.width||!bounds.height){updateDirections(null);hide();return}
      if(traceState.rtl)drawTraces(left,right,a,bounds)
      else drawPattern(left,target,a,bounds)
    }
    else{updateDirections(null);hide()}
  }
  function drawPattern(left,right,a,b){
    const reference=traceState.pattern
    // Scroll frames reuse the selected card while it remains mounted.
    if(!patternCard||!right.contains(patternCard)||patternCard.dataset.id!==reference.id){
      patternCard=right.querySelector('.pattern-card[data-id="'+CSS.escape(reference.id)+'"]')
    }
    const card=patternCard
    if(!card||!a.width||!a.height||!b.width||!b.height){hide();return}
    // The reference belongs to the whole pattern. Its header may be scrolled
    // out of view while a checkpoint in the same card remains visible.
    const rect=card.getBoundingClientRect()
    const top=Math.max(rect.top,b.top,0),bottom=Math.min(rect.bottom,b.bottom,innerHeight)
    if(bottom<=top||rect.right<=b.left||rect.left>=b.right){hide();return}
    const stacked=workspace.classList.contains('stacked')&&Math.abs(a.top-b.top)>Math.abs(a.left-b.left)+20
    const side=a.left<b.left
    const measure=createRowGeometry(), measureText=createTextGeometry()
    const sourceBoundsRect=sourceBounds(left,a)
    const sources=[], seen=new Set()
    let overflowed=false
    const artifact=firstSourceArtifact(left)
    const window=artifact&&visibleSourceLines(sourceRows(left,artifact),sourceBoundsRect,measure,true,true)
    if(!window){hide();return}
    // Pixel scrolling changes endpoint geometry, but the candidate set only
    // changes when the visible source lines change.
    const candidateKey=JSON.stringify([reference.id,artifact,window.first,window.last])
    const candidates=patternResolution.get(candidateKey,()=>boundedPatternCandidates(
      reference.resolveSources?reference.resolveSources(artifact,window):reference.sources||[]))
    let examined=0
    for(const anchor of candidates){
      // Dense overlapping anchors can share one visible point. Bound geometry
      // work even when none of the first candidates yield distinct endpoints.
      if(examined++>=256){overflowed=true;break}
      if(!anchor?.valid)continue
      let source=null
      for(const row of visibleSpanElements(sourceRows(left,anchor.artifact),anchor.snapshot.span,sourceBoundsRect,measure)){
        source=sourceRangePoint(row,anchor.snapshot.span,sourceBoundsRect,stacked||side?'right':'left',measureText)
        if(source)break
      }
      if(!source)continue
      const key=source.x+','+source.y
      if(seen.has(key))continue
      seen.add(key)
      if(sources.length===3){overflowed=true;break}
      sources.push(source)
    }
    if(!sources.length){hide();return}
    const target={x:stacked?Math.min(rect.right,b.right):side?b.left:b.right,y:(top+bottom)/2}
    const paths=patternConnectorPaths(sources,target,a,b,stacked,side)
    if(!paths.length){hide();return}
    drawOverflow(overflowed,a,b,stacked,side)
    const geometry=JSON.stringify([paths,sources,target,overflowed,reference.id,reference.state])
    if(geometry===lastGeometry)return
    lastGeometry=geometry
    path.style.display='';path.setAttribute('d',paths.join(' '))
    button.title='要求と検証パタンの登録参照 · '+reference.id+' · '+reference.state+
      (overflowed?' · 一部省略。関連箇所一覧を確認してください。':'')
    for(let i=0;i<dots.length;i++){
      const point=i<sources.length?sources[i]:i===sources.length?target:null,dot=dots[i]
      if(!point){dot.style.display='none';continue}
      dot.setAttribute('cx',point.x);dot.setAttribute('cy',point.y);dot.style.display=''
    }
    svg.style.display=''
  }
  function sourceRows(pane,artifact){
    let entry=sourceCache.get(pane)
    if(!entry){
      entry=groupSourceRows(pane.querySelectorAll('[data-source-line]:not(.sv-fold-hidden)'))
      sourceCache.set(pane,entry)
    }
    return entry.get(artifact)||[]
  }
  function firstSourceArtifact(pane){
    // Populate the mounted-row cache once. Avoid a DOM query on every
    // scrolling frame just to discover the current artifact.
    if(!sourceCache.has(pane))sourceRows(pane,null)
    return sourceCache.get(pane)?.keys().next().value
  }
  function sourceBounds(pane,bounds){
    const header=pane.firstElementChild
    return sourceViewportBounds(bounds,header?.classList.contains('paging')?header.getBoundingClientRect():null)
  }
  function drawTraces(left,right,a,b){
    const measure=createRowGeometry(), measureText=createTextGeometry()
    const leftBounds=sourceBounds(left,a), rightBounds=sourceBounds(right,b)
    const paths=[], endpoints=[]
    const stacked=workspace.classList.contains('stacked')&&Math.abs(a.top-b.top)>Math.abs(a.left-b.left)+20
    const side=a.left<b.left
    const measured=new Map(), drawnPoints=new Set()
    function point(pane,anchor,bounds,direction){
      bounds=pane===left?leftBounds:rightBounds
      const span=anchor.snapshot.span
      // Several anchors can address the same source range. Geometry depends
      // on the range, not the anchor ID, and is reusable within this frame.
      let paneMeasurements=measured.get(pane)
      if(!paneMeasurements){paneMeasurements=new Map();measured.set(pane,paneMeasurements)}
      let ranges=paneMeasurements.get(anchor.artifact)
      if(!ranges){ranges=new Map();paneMeasurements.set(anchor.artifact,ranges)}
      const key=[span.startLine,span.startColumn,span.endLine,span.endColumn,direction].join('/')
      if(ranges.has(key))return ranges.get(key)
      let result=null
      for(const row of visibleSpanElements(sourceRows(pane,anchor.artifact),span,bounds,measure)){
        result=sourceRangePoint(row,span,bounds,direction,measureText)
        if(result)break
      }
      ranges.set(key,result);return result
    }
    function visible(pane,anchor,bounds){
      const direction=pane===left?(stacked||side?'right':'left'):(stacked||!side?'right':'left')
      return !!point(pane,anchor,bounds,direction)
    }
    let edges=traceState.edges
    if(traceState.resolve){
      const artifact=firstSourceArtifact(right)
      const destinationWindow=artifact&&visibleSourceLines(sourceRows(right,artifact),rightBounds,measure,true,true)
      const sourceArtifact=firstSourceArtifact(left)
      const sourceWindow=sourceArtifact&&visibleSourceLines(sourceRows(left,sourceArtifact),leftBounds,measure,true,true)
      updateDirections(traceState.directions?.({artifact,sourceArtifact,sourceWindow,destinationWindow})||null)
      // Horizontal scrolling can reveal a different range on the same lines.
      const key=JSON.stringify([sourceArtifact,sourceWindow,left.scrollLeft,a.width,
        artifact,destinationWindow,right.scrollLeft,b.width])
      edges=sourceWindow&&destinationWindow?traceResolution.get(key,()=>
        traceState.resolve({destinationWindow,sourceArtifact,sourceWindow,acceptSource:anchor=>visible(left,anchor,a),
          acceptDest:anchor=>visible(right,anchor,b)})):[]
    }
    const grouped=Array.isArray(edges)?null:edges
    const overflowed=grouped?(grouped.overflow||grouped.groups.length>3):edges.length>3
    const groups=grouped?grouped.groups.slice(0,3).map(g=>({
      sources:new Map(g.sources.map(a=>[a.id,a])),
      destinations:new Map(g.destinations.map(a=>[a.id,a]))
    })):groupTraceEndpoints(edges.slice(0,3))
    for(const [lane,group] of groups.entries()){
      const sources=[...group.sources.values()].map(anchor=>point(left,anchor,a,stacked||side?'right':'left')).filter(Boolean)
      const destinations=[...group.destinations.values()].map(anchor=>point(right,anchor,b,stacked||!side?'right':'left')).filter(Boolean)
      if(!sources.length||!destinations.length)continue
      const geometry=traceGutterGeometry(sources,destinations,a,b,stacked,side,lane,groups.length)
      if(!geometry)continue
      paths.push(...geometry.paths)
      for(const p of geometry.endpoints){
        const key=p.join(',')
        if(drawnPoints.has(key))continue
        drawnPoints.add(key);endpoints.push(p)
      }
    }
    if(!paths.length){
      hide(overflowed)
      return
    }
    drawOverflow(overflowed,a,b,stacked,side)
    button.title=indexPending?'関連線の索引を準備中':indexError?'関連線の索引を取得できませんでした':
      '要求とRTLのTrace単位の関連。個別範囲の一対一対応は示しません。'+(overflowed?' 一部省略。関連箇所一覧で確認できます。':'')
    const geometry=JSON.stringify([paths,endpoints])
    if(geometry===lastGeometry)return
    lastGeometry=geometry;path.style.display='';path.setAttribute('d',paths.join(' '))
    for(let i=0;i<dots.length;i++){
      const point=endpoints[i], dot=dots[i]
      if(!point){dot.style.display='none';continue}
      dot.setAttribute('cx',point[0]);dot.setAttribute('cy',point[1]);dot.style.display=''
    }
    svg.style.display=''
  }
  button.addEventListener('click',()=>{
    enabled=!enabled
    updateDirections()
    lastTraceFrame=''
    button.setAttribute('aria-pressed',String(enabled))
    schedule()
  })
  workspace.addEventListener('scroll',schedule,true)
  workspace.addEventListener('sv-fold-changed',()=>{sourceCache.delete(panes[1]);schedule()})
  window.addEventListener('resize',schedule)
  window.addEventListener('sael:split-orientation',schedule)
  window.addEventListener('sael:trace-edges',event=>{
    geometryEpoch++;lastTraceFrame=''
    retry.hidden=true
    traceState=event.detail;indexPending=event.detail.indexState?.pending||0;indexError=!!event.detail.indexState?.error
    updateDirections()
    if(indexPending)button.setAttribute('aria-busy','true');else button.removeAttribute('aria-busy')
    clearResolutions();schedule()
  })
  window.addEventListener('sael:trace-index-state',event=>{
    geometryEpoch++;lastTraceFrame=''
    retry.hidden=!event.detail.retryable
    indexPending=event.detail.pending;indexError ||= event.detail.error
    button.setAttribute('aria-busy',String(indexPending>0))
    clearResolutions();schedule()
  })
  new ResizeObserver(schedule).observe(workspace)
  document.fonts?.addEventListener('loadingdone',()=>{geometryEpoch++;schedule()})
  const observer=new MutationObserver(changes=>{
    let redraw=false, clear=false
    const changedRows=new Set()
    for(const change of changes){
      const pane=panes.find(p=>p.contains(change.target))
      if(!pane)continue
      const target=change.target.nodeType===1?change.target:change.target.parentElement
      const row=target?.closest('[data-source-line]')
      // Source rows can be mounted inside a pane's nested preview as well as
      // directly under the pane. Invalidate the row index for either case.
      if(!(row&&change.type==='childList')&&sourceRowsChanged(change)){
        sourceCache.delete(pane);clear=true;redraw=true
      }
      if(row&&(change.type==='characterData'||change.type==='childList'||change.attributeName==='data-source-start'))
        changedRows.add(row)
      if(change.type==='childList'&&change.target===pane){
        sourceCache.delete(pane);clear=true;redraw=true
      }
      // Syntax spans inside a source row cannot introduce connector endpoints.
      // Avoid walking their subtrees for every highlighting mutation.
      if(!(row&&change.type==='childList')&&affectsConnectorRows(change)){
        clear=true;redraw=true
      }
      if(change.target===pane)redraw=true
    }
    for(const row of changedRows)if(invalidateSourceRange(row)){redraw=true;clear=true}
    if(clear)clearResolutions()
    if(comparePanel&&changes.some(change=>comparePanel.contains(change.target)))redraw=true
    if(redraw||changedRows.size){geometryEpoch++;schedule()}
  })
  for(const pane of panes)observer.observe(pane,{childList:true,characterData:true,subtree:true,attributes:true,
    attributeOldValue:true,attributeFilter:['hidden','class','data-linked','data-source-start','data-source-line','data-source-artifact']})
  if(comparePanel)observer.observe(comparePanel,{childList:true,subtree:true,attributes:true,
    attributeFilter:['hidden','class','aria-pressed']})
  schedule()
}
