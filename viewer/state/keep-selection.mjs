// A resize must not push the item the reviewer is working on out of its pane. Remember whether the item was
// visible before the size changed and, only in that case, bring it back to the middle of the pane. A pane the
// reviewer had scrolled away from the item on purpose is left alone.
export function isVisible(pane,item,margin=1){
  // A very short pane cannot contain a whole row. Align its start and
  // consider that the best achievable placement.
  if(item.bottom-item.top>pane.bottom-pane.top)
    return Math.abs(item.top-pane.top)<=margin
  return item.top>=pane.top-margin&&item.bottom<=pane.bottom+margin
}

// Scroll offset that centres the item in the pane; null when it is already visible or cannot be placed.
export function revealOffset(pane,item,scrollTop,wasVisible){
  if(!wasVisible||isVisible(pane,item))return null
  const target=scrollTop+(item.top-pane.top)-Math.max(0,(pane.bottom-pane.top-(item.bottom-item.top))/2)
  return Number.isFinite(target)?Math.max(0,Math.round(target)):null
}

// A multiline selection may start above the viewport. Keep the visible row
// the reviewer is reading, using the ordered source rows to find it.
export function findVisibleSelection(pane,rows=pane.querySelectorAll('.selected')){
  if(!rows.length)return null
  const bounds=pane.getBoundingClientRect()
  let lo=0,hi=rows.length
  while(lo<hi){
    const mid=(lo+hi)>>>1
    if(rows[mid].getBoundingClientRect().bottom<=bounds.top)lo=mid+1
    else hi=mid
  }
  return lo<rows.length&&rows[lo].getBoundingClientRect().top<bounds.bottom?rows[lo]:rows[0]
}

export function keepSelectionVisible(pane,find,suspended=()=>false){
  let wasVisible=false, remembered=null, identity=null, dimensions=null, userAway=false, userScroll=false
  let selectedRows=null
  // Source windows can contain thousands of rows. Reuse the static NodeList
  // between DOM changes, including across scroll events. takeRecords covers
  // a selection changed synchronously before the observer callback runs.
  const findSelection=()=>{
    if(find)return find()
    if(observer.takeRecords?.().length)onMutation()
    if(!selectedRows)selectedRows=pane.querySelectorAll('.selected')
    return findVisibleSelection(pane,selectedRows)
  }
  for(const event of ['wheel','touchmove','pointerdown','keydown'])
    pane.addEventListener(event,()=>{userScroll=true},{passive:true})
  const rects=(item)=>{
    return item?{pane:pane.getBoundingClientRect(),item:item.getBoundingClientRect()}:null
  }
  const remember=()=>{
    remembered=findSelection()
    if(remembered?.dataset?.sourceLine!==identity?.line||remembered?.dataset?.sourceArtifact!==identity?.artifact)
      userAway=false
    const bounds=pane.getBoundingClientRect()
    dimensions=[bounds.right-bounds.left,bounds.bottom-bounds.top]
    identity=remembered?.dataset?.sourceLine?{
      line:remembered.dataset.sourceLine,artifact:remembered.dataset.sourceArtifact}:null
    const r=rects(remembered)
    wasVisible=Boolean(r&&isVisible(r.pane,r.item))
  }
  const restore=()=>{
    const bounds=pane.getBoundingClientRect()
    dimensions=[bounds.right-bounds.left,bounds.bottom-bounds.top]
    const replacement=identity&&/^\d+$/.test(identity.line)?
      pane.querySelector('[data-source-line="'+identity.line+'"]'):null
    const same=replacement?.dataset.sourceArtifact===identity?.artifact&&replacement?.matches('.selected')?replacement:null
    const item=remembered&&pane.contains(remembered)&&remembered.matches('.selected')?remembered:same||findSelection()
    const r=rects(item)
    if(!r)return false
    const top=revealOffset(r.pane,r.item,pane.scrollTop,wasVisible||!userAway)
    if(top===null)return false
    pane.scrollTop=top
    return true
  }
  // Scrolls caused by the resize itself (clamping) must not overwrite what the reviewer last saw.
  pane.addEventListener('scroll',()=>{
    const r=pane.getBoundingClientRect()
    const resized=dimensions&&(dimensions[0]!==r.right-r.left||dimensions[1]!==r.bottom-r.top)
    if(!suspended()&&!resized){
      const previous=identity, previousItem=remembered
      remember()
      // Scrollbar drags and accessibility/programmatic scrolling need not
      // produce a wheel or pointer event on the pane itself.
      const same=identity&&previous?identity.line===previous.line&&identity.artifact===previous.artifact:
        remembered===previousItem
      if(userScroll||same)userAway=!!remembered&&!wasVisible
    }
    userScroll=false
  },{passive:true})
  // Selection can change without scrolling (for example after a request jump).
  // Record the rendered selection while the pane still has its old size.
  let selectionFrame=0
  const onMutation=()=>{
    selectedRows=null
    if(selectionFrame)return
    selectionFrame=requestAnimationFrame(()=>{
      selectionFrame=0
      const r=pane.getBoundingClientRect()
      const item=findSelection()
      // A visible selection is safe to remember even if the pane was hidden
      // or its dimensions changed since the previous render.
      if(!suspended()&&item&&isVisible(r,item.getBoundingClientRect()))remember()
    })
  }
  const observer=new MutationObserver(onMutation)
  observer.observe(pane,{childList:true,subtree:true,attributes:true,attributeFilter:['class']})
  remember()
  // Layout changes can resize a pane without a window resize (splitters,
  // docks and embedded workspaces). Preserve the last visible selection.
  const resizeObserver=new ResizeObserver(()=>{
    const bounds=pane.getBoundingClientRect()
    const width=bounds.right-bounds.left,height=bounds.bottom-bounds.top
    if(!width||!height||!dimensions)return
    if(dimensions[0]===width&&dimensions[1]===height)return
    if(!userAway&&!suspended())restore()
    else dimensions=[width,height]
  })
  resizeObserver.observe(pane)
  const preserveScroll=()=>{remember();userAway=true}
  return {remember,restore,preserveScroll}
}
