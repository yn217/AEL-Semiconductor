import {sourceSelectionPoint} from './pointer-source-range.mjs'
import {sourceRangePoint} from '../../rendering/trace-edges.mjs'

function horizontalPoint(row,span,bounds){
  if(span.startLine!==span.endLine)return null
  const rect=row.getBoundingClientRect()
  const full={left:-1e9,right:1e9,top:rect.top,bottom:rect.bottom,width:2e9,height:rect.height}
  const visible={...full,left:bounds.left,right:bounds.right,width:bounds.width}
  if(sourceRangePoint(row,span,visible,'left'))return null
  return sourceRangePoint(row,span,full,'left')
}

// Locate a selected source line without changing selection or fetching source.
export function sourceLocation(pane,view,anchor){
  const span=anchor?.snapshot?.span
  if(!view||!span||view.art!==anchor.artifact||!pane.getClientRects().length)return null
  const line=span.startLine
  if(!Number.isSafeInteger(line)||line<1)return null
  const row=pane.querySelector('[data-source-line="'+line+'"]')
  if(!row)return line<view.first?'above':line>=view.first+view.rows.length?'below':null
  if(row.classList.contains('sv-fold-hidden')||!row.getClientRects().length)return 'folded'
  const bounds=pane.getBoundingClientRect(), rect=row.getBoundingClientRect()
  const header=pane.firstElementChild?.classList.contains('paging')?pane.firstElementChild.getBoundingClientRect().height:0
  if(rect.bottom<=bounds.top+header)return 'above'
  if(rect.top>=bounds.bottom)return 'below'
  const point=horizontalPoint(row,span,bounds)
  if(point&&point.x<bounds.left)return 'left'
  if(point&&point.x>bounds.right)return 'right'
  return 'visible'
}

export function setupSourceLocations(panes,getView,reveal){
  const selected=new Map(), buttons=new Map(), carets=new Map(), positions=new Map()
  const entries=Object.entries(panes)
  const dirty=new Set(), listeners=new Map()
  let frame=0
  function update(){
    frame=0
    // Read affected pane geometries before changing either pane's controls.
    // Updating a jump button can move the other pane's viewport.
    const pending=[...dirty];dirty.clear()
    const measurements=pending.map(id=>{
      const button=buttons.get(id)
      const view=getView(id)
      return {id,button,view,location:sourceLocation(panes[id],view,selected.get(id))}
    })
    let layoutChanged=false
    for(const {id,button,view,location} of measurements){
      const position=positions.get(id)
      if(position&&(position.art!==view?.art||position.hash!==view?.hash)){
        positions.delete(id);carets.get(id).hidden=true
      }
      const hidden=!['above','below','left','right','folded'].includes(location)
      if(button.hidden!==hidden){button.hidden=hidden;layoutChanged=true}
      if(!hidden){
        const text=({above:'↑ 選択範囲へ',below:'↓ 選択範囲へ',left:'← 選択範囲へ',
          right:'→ 選択範囲へ',folded:'折り畳み内の選択範囲へ'})[location]
        if(button.textContent!==text)button.textContent=text
      }
    }
    if(layoutChanged)schedule()
  }
  function schedulePane(id){dirty.add(id);if(!frame)frame=requestAnimationFrame(update)}
  function schedule(){for(const [id] of entries)schedulePane(id)}
  function selectionChanged(){
    const selection=window.getSelection(), node=selection?.focusNode
    if(!node)return
    for(const [id,pane] of entries){
      if(!pane.contains(node))continue
      const point=sourceSelectionPoint(node,selection.focusOffset), view=getView(id)
      if(!point||!view||point.row.dataset.sourceArtifact!==view.art)return
      const label=carets.get(id)
      positions.set(id,{art:view.art,hash:view.hash})
      const value=`原文 L${point.line}:${point.column}`
      if(label.textContent!==value)label.textContent=value
      label.hidden=false
      return
    }
  }
  let selectionFrame=0
  function onSelection(){
    const node=window.getSelection()?.focusNode
    if(!node||!entries.some(([,pane])=>pane.contains(node)))return
    if(!selectionFrame)selectionFrame=requestAnimationFrame(()=>{selectionFrame=0;selectionChanged()})
  }
  for(const [id,pane] of entries){
    const button=document.createElement('button')
    button.type='button';button.className='source-location-jump';button.hidden=true
    button.onclick=()=>{
      const anchor=selected.get(id),view=getView(id)
      if(!anchor||view?.art!==anchor.artifact)return
      const pane=panes[id],location=sourceLocation(pane,view,anchor)
      if(location==='left'||location==='right'){
        const span=anchor.snapshot.span,row=pane.querySelector('[data-source-line="'+span.startLine+'"]')
        const bounds=pane.getBoundingClientRect(),point=row&&horizontalPoint(row,span,bounds)
        if(point)pane.scrollLeft+=point.x-bounds.left-bounds.width*.25
      }else reveal(id,view,anchor)
    }
    const changed=()=>schedulePane(id)
    listeners.set(id,changed)
    pane.before(button);pane.addEventListener('scroll',changed,{passive:true})
    pane.addEventListener('sv-fold-changed',changed);buttons.set(id,button)
    const caret=document.createElement('small')
    caret.className='source-caret-status';caret.hidden=true
    const heading=pane.parentElement.querySelector(':scope > h2')
    if(heading)heading.append(caret)
    else pane.before(caret)
    carets.set(id,caret)
  }
  document.addEventListener('selectionchange',onSelection)
  window.addEventListener('resize',schedule)
  window.addEventListener('sael:split-measure',schedule)
  return {set(id,anchor){
      if((selected.get(id)||null)===(anchor||null))return
      if(anchor)selected.set(id,anchor);else selected.delete(id)
      schedulePane(id)
    },schedule(id){if(id&&panes[id])schedulePane(id);else schedule()},
    dispose(){if(frame)cancelAnimationFrame(frame);window.removeEventListener('resize',schedule)
      if(selectionFrame)cancelAnimationFrame(selectionFrame)
      document.removeEventListener('selectionchange',onSelection)
      window.removeEventListener('sael:split-measure',schedule)
      for(const [id,button] of buttons){panes[id].removeEventListener('scroll',listeners.get(id))
        panes[id].removeEventListener('sv-fold-changed',listeners.get(id));button.remove();carets.get(id).remove()}
      buttons.clear();selected.clear();carets.clear();positions.clear();listeners.clear();dirty.clear()}}
}
