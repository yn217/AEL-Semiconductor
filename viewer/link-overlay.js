// Draw the selected requirement's visible highlights through the pane gutter.
// A shared trunk represents the selection as a whole, without inventing
// individual anchor-to-anchor relationships.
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
  const rowCache=new Map()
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
  button.addEventListener('click',()=>{
    enabled=!enabled
    button.setAttribute('aria-pressed',String(enabled))
    schedule()
  })
  workspace.addEventListener('scroll',schedule,true)
  window.addEventListener('resize',schedule)
  new ResizeObserver(schedule).observe(workspace)
  const observer=new MutationObserver(changes=>{
    let redraw=false
    for(const pane of panes){
      for(const change of changes){
        if(!pane.contains(change.target))continue
        const endpoints=affectsConnectorRows(change)
        if(endpoints)rowCache.delete(pane)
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
