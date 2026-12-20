import {visibleSpanElements,visibleSpanRow,sourceRangePoint,visibleSourceLines,createRowGeometry,createTraceResolutionCache,groupTraceEndpoints} from './trace-edges.mjs'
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
// A selected checkpoint is more precise than its enclosing active card.
// Keeping both creates overlapping rectangles and breaks the row search.
export function connectorRows(pane){
  const selector='[data-linked], .cp.selected-cp'
  return Array.from(pane.querySelectorAll(selector+', article.active')).filter(row=>
    !row.closest('[hidden]')&&(!row.matches('article.active')||!row.querySelector(selector)))
}

const connectorSelector='[data-linked], .cp.selected-cp, article.active'
export function visibleConnectorPoints(rows,bounds,limit=8){
  const points=[]
  let count=0,lo=0,hi=rows.length
  if(!bounds.width||!bounds.height)return {points,count}
  while(lo<hi){
    const mid=(lo+hi)>>>1
    if(rows[mid].getBoundingClientRect().bottom<=bounds.top)lo=mid+1
    else hi=mid
  }
  for(let i=lo;i<rows.length;i++){
    const rect=rows[i].getBoundingClientRect()
    if(rect.top>=bounds.bottom)break
    const top=Math.max(rect.top,bounds.top),bottom=Math.min(rect.bottom,bounds.bottom)
    if(bottom>top){count++;if(points.length<limit)points.push((top+bottom)/2)}
  }
  return {points,count}
}

export function visibleConnectorXs(rows,bounds,limit=8){
  const xs=[]
  let count=0
  if(!bounds.width||!bounds.height)return {xs,count}
  let lo=0,hi=rows.length
  while(lo<hi){
    const mid=(lo+hi)>>>1
    if(rows[mid].getBoundingClientRect().bottom<=bounds.top)lo=mid+1
    else hi=mid
  }
  for(let i=lo;i<rows.length;i++){
    const r=rows[i].getBoundingClientRect()
    if(r.top>=bounds.bottom)break
    const left=Math.max(r.left,bounds.left),right=Math.min(r.right,bounds.right)
    if(r.bottom>bounds.top&&right>left){
      count++
      if(xs.length<limit)xs.push(left+Math.min(80,(right-left)/2))
    }
  }
  return {xs,count}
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
  let enabled=true, frame=0, lastGeometry='', compareVisible=false, compareGeometry=''
  let traceState=null
  const rowCache=new Map()
  const sourceCache=new Map()
  const traceResolution=createTraceResolutionCache()
  function hide(){
    path.style.display='none'
    overflow.style.display='none'
    button.title='表示中の関連範囲を線で結びます'
    for(const dot of dots)dot.style.display='none'
    svg.style.display=compareVisible?'':'none'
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
  function points(pane){
    const bounds=pane.getBoundingClientRect()
    if(!bounds.width||!bounds.height)return {points:[],count:0}
    let rows=rowCache.get(pane)
    if(!rows){
      rows=connectorRows(pane)
      rowCache.set(pane,rows)
    }
    return visibleConnectorPoints(rows,bounds)
  }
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
    if(!enabled){hide();return}
    const left=panes[0], right=panes[1].hidden?panes[2]:panes[1]
    const a=left.getBoundingClientRect(), b=right.getBoundingClientRect()
    if(traceState?.rtl){drawTraces(left,right,a,b);return}
    if(workspace.classList.contains('stacked')&&Math.abs(a.top-b.top)>Math.abs(a.left-b.left)+20){
      drawStacked(left,right,a,b);return
    }
    const leftPoints=points(left),rightPoints=points(right)
    const lp=leftPoints.points,rp=rightPoints.points
    if(!lp.length||!rp.length){hide();return}
    const leftFirst=a.left<b.left
    const x1=leftFirst?a.right:b.right, x2=leftFirst?b.left:a.left
    if(x2<=x1){hide();return}
    const mid=(x1+x2)/2, first=leftFirst?lp:rp, second=leftFirst?rp:lp
    const omitted=leftPoints.count+rightPoints.count-lp.length-rp.length
    button.title=`表示中の関連範囲 ${leftPoints.count} / ${rightPoints.count} 件`+(omitted?` · 線の省略 ${omitted} 件`:'')
    overflow.style.display=omitted?'':'none'
    if(omitted){
      overflow.textContent=`+${omitted}`
      overflow.setAttribute('x',mid);overflow.setAttribute('y',Math.max(a.top,b.top)+14)
      overflow.setAttribute('text-anchor','middle')
    }
    const paths=[]
    for(const y of first)paths.push(`M${x1} ${y} C${mid} ${y} ${mid} ${y} ${mid} ${y}`)
    for(const y of second)paths.push(`M${mid} ${y} C${mid} ${y} ${mid} ${y} ${x2} ${y}`)
    paths.push(`M${mid} ${Math.min(...first,...second)} V${Math.max(...first,...second)}`)
    const dotPositions=[...first.map(y=>[x1,y]),...second.map(y=>[x2,y])]
    const geometry=JSON.stringify([paths,dotPositions,omitted])
    if(geometry===lastGeometry)return
    lastGeometry=geometry
    path.style.display=''
    path.setAttribute('d',paths.join(' '))
    for(let i=0;i<dots.length;i++){
      const dot=dots[i], point=dotPositions[i]
      if(!point){dot.style.display='none';continue}
      dot.setAttribute('cx',point[0]);dot.setAttribute('cy',point[1])
      dot.style.display=''
    }
    svg.style.display=''
  }
  function sourceRows(pane,artifact){
    let entry=sourceCache.get(pane)
    if(!entry){
      entry=new Map()
      for(const row of pane.querySelectorAll('[data-source-line]')){
        const id=row.dataset.sourceArtifact
        if(!entry.has(id))entry.set(id,[])
        entry.get(id).push(row)
      }
      sourceCache.set(pane,entry)
    }
    return entry.get(artifact)||[]
  }
  function drawTraces(left,right,a,b){
    const measure=createRowGeometry()
    const paths=[], endpoints=[]
    const stacked=workspace.classList.contains('stacked')&&Math.abs(a.top-b.top)>Math.abs(a.left-b.left)+20
    const side=a.left<b.left
    const measured=new Map(), drawnPoints=new Set()
    function point(pane,anchor,bounds,direction){
      const key=pane.id+'|'+anchor.id+'|'+direction
      if(measured.has(key))return measured.get(key)
      const span=anchor.snapshot.span
      let result=null
      for(const row of visibleSpanElements(sourceRows(pane,anchor.artifact),span,bounds,measure)){
        result=sourceRangePoint(row,span,bounds,direction)
        if(result)break
      }
      measured.set(key,result);return result
    }
    const visibility=new Map()
    function visible(pane,anchor,bounds){
      const key=pane.id+'|'+anchor.id
      if(!visibility.has(key))visibility.set(key,!!visibleSpanRow(sourceRows(pane,anchor.artifact),anchor.snapshot.span,bounds,measure))
      return visibility.get(key)
    }
    let edges=traceState.edges
    if(traceState.resolve){
      const artifact=right.querySelector('[data-source-line]')?.dataset.sourceArtifact
      const destinationWindow=artifact&&visibleSourceLines(sourceRows(right,artifact),b,measure)
      const sourceArtifact=left.querySelector('[data-source-line]')?.dataset.sourceArtifact
      const sourceWindow=sourceArtifact&&visibleSourceLines(sourceRows(left,sourceArtifact),a,measure)
      const key=JSON.stringify([sourceArtifact,sourceWindow,artifact,destinationWindow])
      edges=sourceWindow&&destinationWindow?traceResolution.get(key,()=>
        traceState.resolve({destinationWindow,acceptSource:anchor=>visible(left,anchor,a),
          acceptDest:anchor=>visible(right,anchor,b)})):[]
    }
    const grouped=Array.isArray(edges)?null:edges
    const overflowed=grouped?(grouped.overflow||grouped.groups.length>3):edges.length>3
    const groups=grouped?grouped.groups.slice(0,3).map(g=>({
      sources:new Map(g.sources.map(a=>[a.id,a])),
      destinations:new Map(g.destinations.map(a=>[a.id,a]))
    })):groupTraceEndpoints(edges.slice(0,3))
    for(const group of groups){
      const sources=[...group.sources.values()].map(anchor=>point(left,anchor,a,stacked||side?'right':'left')).filter(Boolean)
      const destinations=[...group.destinations.values()].map(anchor=>point(right,anchor,b,stacked||!side?'right':'left')).filter(Boolean)
      if(!sources.length||!destinations.length)continue
      if(stacked){
        const x=Math.min(a.right,b.right)-3
        const points=[...sources,...destinations], ys=points.map(p=>p.y)
        for(const p of points)paths.push(`M${p.x} ${p.y} H${x}`)
        paths.push(`M${x} ${Math.min(...ys)} V${Math.max(...ys)}`)
      }else{
        const x1=side?a.right:a.left, x2=side?b.left:b.right, mid=(x1+x2)/2
        if(side?x2<=x1:x1<=x2)continue
        for(const p of sources)paths.push(`M${p.x} ${p.y} H${mid}`)
        for(const q of destinations)paths.push(`M${mid} ${q.y} H${q.x}`)
        const ys=[...sources,...destinations].map(p=>p.y)
        paths.push(`M${mid} ${Math.min(...ys)} V${Math.max(...ys)}`)
      }
      // Multiple traces can share an anchor. Keep their paths and draw its
      // endpoint once; point() returns the same object for that anchor/pane.
      for(const p of [...sources,...destinations]){
        if(drawnPoints.has(p))continue
        drawnPoints.add(p)
        endpoints.push([p.x,p.y])
      }
    }
    if(!paths.length){hide();return}
    overflow.style.display=overflowed?'':'none'
    if(overflowed){
      overflow.textContent='…'
      overflow.setAttribute('x',stacked?Math.min(a.right,b.right)-14:(side?a.right+b.left:a.left+b.right)/2)
      overflow.setAttribute('y',stacked?(a.bottom+b.top)/2:Math.max(a.top,b.top)+14)
      overflow.setAttribute('text-anchor',stacked?'end':'middle')
    }
    button.title='要求とRTLのTrace単位の関連。個別範囲の一対一対応は示しません。'+(overflowed?' 一部省略。関連箇所一覧で確認できます。':'')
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
  function drawStacked(left,right,a,b){
    function columns(pane,bounds){
      let rows=rowCache.get(pane)
      if(!rows){rows=connectorRows(pane);rowCache.set(pane,rows)}
      return visibleConnectorXs(rows,bounds)
    }
    const l=columns(left,a),r=columns(right,b)
    if(!l.xs.length||!r.xs.length){hide();return}
    const first=a.top<b.top?l:r, second=a.top<b.top?r:l
    const y1=a.top<b.top?a.bottom:b.bottom, y2=a.top<b.top?b.top:a.top
    if(y2<=y1){hide();return}
    const mid=(y1+y2)/2, paths=[], dotsAt=[]
    for(const x of first.xs){paths.push(`M${x} ${y1} V${mid}`);dotsAt.push([x,y1])}
    for(const x of second.xs){paths.push(`M${x} ${mid} V${y2}`);dotsAt.push([x,y2])}
    paths.push(`M${Math.min(...first.xs,...second.xs)} ${mid} H${Math.max(...first.xs,...second.xs)}`)
    const omitted=l.count+r.count-l.xs.length-r.xs.length
    const geometry=JSON.stringify([paths,dotsAt,omitted])
    if(geometry===lastGeometry)return
    lastGeometry=geometry;path.style.display='';path.setAttribute('d',paths.join(' '))
    overflow.style.display=omitted?'':'none'
    if(omitted){
      overflow.textContent='+'+omitted;overflow.setAttribute('x',Math.min(a.right,b.right)-14)
      overflow.setAttribute('y',mid);overflow.setAttribute('text-anchor','end')
    }
    button.title='上下比較 · 表示範囲 '+l.count+' / '+r.count+(omitted?' · 省略 '+omitted:'')
    for(let i=0;i<dots.length;i++){
      const dot=dots[i],point=dotsAt[i]
      if(!point){dot.style.display='none';continue}
      dot.setAttribute('cx',point[0]);dot.setAttribute('cy',point[1]);dot.style.display=''
    }
    svg.style.display=''
  }
  button.addEventListener('click',()=>{
    enabled=!enabled
    button.setAttribute('aria-pressed',String(enabled))
    schedule()
  })
  workspace.addEventListener('scroll',schedule,true)
  window.addEventListener('resize',schedule)
  window.addEventListener('sael:split-orientation',schedule)
  window.addEventListener('sael:trace-edges',event=>{
    traceState=event.detail;traceResolution.clear();schedule()
  })
  new ResizeObserver(schedule).observe(workspace)
  const observer=new MutationObserver(changes=>{
    let redraw=false
    for(const pane of panes){
      for(const change of changes){
        if(!pane.contains(change.target))continue
        if(change.type==='childList'&&change.target===pane){
          sourceCache.delete(pane);traceResolution.clear();redraw=true
        }
        const endpoints=affectsConnectorRows(change)
        if(endpoints){rowCache.delete(pane);traceResolution.clear()}
        // Replacing window rows can move endpoints even if the replaced row
        // itself has no link. Syntax-only edits inside a row cannot do so.
        if(endpoints||change.target===pane)redraw=true
      }
    }
    if(comparePanel&&changes.some(change=>comparePanel.contains(change.target)))redraw=true
    if(redraw)schedule()
  })
  for(const pane of panes)observer.observe(pane,{childList:true,subtree:true,attributes:true,
    attributeOldValue:true,attributeFilter:['hidden','class','data-linked']})
  if(comparePanel)observer.observe(comparePanel,{childList:true,subtree:true,attributes:true,
    attributeFilter:['hidden','class','aria-pressed']})
  schedule()
}
