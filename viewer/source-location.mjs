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
  return rect.bottom<=bounds.top+header?'above':rect.top>=bounds.bottom?'below':'visible'
}

export function setupSourceLocations(panes,getView,reveal){
  const selected=new Map(), buttons=new Map()
  let frame=0
  function update(){
    frame=0
    for(const [id,button] of buttons){
      const anchor=selected.get(id), location=sourceLocation(panes[id],getView(id),anchor)
      button.hidden=!['above','below','folded'].includes(location)
      if(!button.hidden)button.textContent=location==='above'?'↑ 選択範囲へ':location==='below'?'↓ 選択範囲へ':'折り畳み内の選択範囲へ'
    }
  }
  function schedule(){if(!frame)frame=requestAnimationFrame(update)}
  for(const [id,pane] of Object.entries(panes)){
    const button=document.createElement('button')
    button.type='button';button.className='source-location-jump';button.hidden=true
    button.onclick=()=>{const anchor=selected.get(id),view=getView(id);if(anchor&&view?.art===anchor.artifact)reveal(id,view,anchor)}
    pane.before(button);pane.addEventListener('scroll',schedule,{passive:true})
    pane.addEventListener('sv-fold-changed',schedule);buttons.set(id,button)
  }
  window.addEventListener('resize',schedule)
  window.addEventListener('sael:split-measure',schedule)
  return {set(id,anchor){if(anchor)selected.set(id,anchor);else selected.delete(id);schedule()},schedule,
    dispose(){if(frame)cancelAnimationFrame(frame);window.removeEventListener('resize',schedule)
      window.removeEventListener('sael:split-measure',schedule)
      for(const [id,button] of buttons){panes[id].removeEventListener('scroll',schedule)
        panes[id].removeEventListener('sv-fold-changed',schedule);button.remove()}
      buttons.clear();selected.clear()}}
}
