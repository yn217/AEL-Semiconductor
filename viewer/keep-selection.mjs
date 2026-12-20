// A resize must not push the item the reviewer is working on out of its pane. Remember whether the item was
// visible before the size changed and, only in that case, bring it back to the middle of the pane. A pane the
// reviewer had scrolled away from the item on purpose is left alone.
export function isVisible(pane,item,margin=1){
  return item.top>=pane.top-margin&&item.bottom<=pane.bottom+margin
}

// Scroll offset that centres the item in the pane; null when it is already visible or cannot be placed.
export function revealOffset(pane,item,scrollTop,wasVisible){
  if(!wasVisible||isVisible(pane,item))return null
  const target=scrollTop+(item.top-pane.top)-Math.max(0,(pane.bottom-pane.top-(item.bottom-item.top))/2)
  return Number.isFinite(target)?Math.max(0,Math.round(target)):null
}

export function keepSelectionVisible(pane,find,suspended=()=>false){
  let wasVisible=false
  const rects=()=>{
    const item=find()
    return item?{pane:pane.getBoundingClientRect(),item:item.getBoundingClientRect()}:null
  }
  const remember=()=>{const r=rects();wasVisible=Boolean(r&&isVisible(r.pane,r.item))}
  const restore=()=>{
    const r=rects()
    if(!r)return false
    const top=revealOffset(r.pane,r.item,pane.scrollTop,wasVisible)
    if(top===null)return false
    pane.scrollTop=top
    return true
  }
  // Scrolls caused by the resize itself (clamping) must not overwrite what the reviewer last saw.
  pane.addEventListener('scroll',()=>{if(!suspended())remember()},{passive:true})
  remember()
  return {remember,restore}
}
