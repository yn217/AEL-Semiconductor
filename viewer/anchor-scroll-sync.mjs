// Align the start rows of the selected, explicitly identified source anchors.
// The panes may contain different text and line heights, so proportional
// scroll positions are not a reliable correspondence.
export function anchorScrollDelta(sourceTop,targetTop,sourceHeader=0,targetHeader=0){
  return (targetTop-targetHeader)-(sourceTop-sourceHeader)
}

const anchorLookups=new WeakMap()
export function selectedScrollAnchor(anchors,artifact=null,explicit=null){
  if(explicit?.valid&&(!artifact||explicit.artifact===artifact))return explicit
  if(!artifact||anchors.length<1024){
    return anchors.find(anchor=>anchor?.valid&&(!artifact||anchor.artifact===artifact))||null
  }
  // The snapshot's anchor list is immutable. Scan it incrementally so switching
  // between files never repeatedly walks the same large prefix.
  let state=anchorLookups.get(anchors)
  if(!state){state={first:new Map(),cursor:0};anchorLookups.set(anchors,state)}
  if(state.first.has(artifact))return state.first.get(artifact)
  while(state.cursor<anchors.length){
    if(state.first.size>=4096)return anchors.find(anchor=>anchor?.valid&&anchor.artifact===artifact)||null
    const anchor=anchors[state.cursor++]
    if(!anchor?.valid||!anchor.artifact)continue
    if(state.first.size<4096&&!state.first.has(anchor.artifact))state.first.set(anchor.artifact,anchor)
    if(anchor.artifact===artifact)return state.first.get(artifact)||anchor
  }
  return null
}

export function setupAnchorScrollSync(button,panes){
  let pair=null,enabled=false,frame=0,driver=null
  const expected=new Map()
  function row(pane,anchor){
    if(!anchor?.valid)return null
    const line=anchor.snapshot?.span?.startLine
    if(!Number.isSafeInteger(line)||line<1)return null
    const candidate=pane.querySelector('[data-source-line="'+line+'"][data-source-artifact="'+CSS.escape(anchor.artifact)+'"]')
    return candidate?.getClientRects().length?candidate:null
  }
  function header(pane){
    const first=pane.firstElementChild
    return first?.classList.contains('paging')?first.getBoundingClientRect().height:0
  }
  function align(from){
    frame=0
    if(!enabled||!pair)return
    const to=1-from, a=panes[from], b=panes[to]
    const source=row(a,pair[from]),target=row(b,pair[to])
    if(!source||!target){
      button.textContent='アンカー同期スクロール · 待機'
      button.title='両方のアンカー行が読み込まれると同期します'
      return
    }
    button.textContent='アンカー同期スクロール'
    button.title='選択アンカーを基準に両ペインを同期します'
    const ar=a.getBoundingClientRect(),br=b.getBoundingClientRect()
    const delta=anchorScrollDelta(source.getBoundingClientRect().top-ar.top,
      target.getBoundingClientRect().top-br.top,header(a),header(b))
    if(Math.abs(delta)<1)return
    const next=Math.max(0,Math.min(b.scrollHeight-b.clientHeight,b.scrollTop+delta))
    if(Math.abs(next-b.scrollTop)<1)return
    expected.set(b,next)
    b.scrollTop=next
    expected.set(b,b.scrollTop)
  }
  function scroll(index){
    const pane=panes[index],wanted=expected.get(pane)
    if(wanted!==undefined){
      expected.delete(pane)
      if(Math.abs(pane.scrollTop-wanted)<1)return
    }
    if(!enabled||!pair)return
    driver=index
    if(!frame)frame=requestAnimationFrame(()=>align(driver))
  }
  panes.forEach((pane,index)=>pane.addEventListener('scroll',()=>scroll(index),{passive:true}))
  function update(){
    button.disabled=!pair
    button.setAttribute('aria-pressed',String(enabled))
    button.textContent='アンカー同期スクロール'
    button.title=!pair?'選択要求の仕様・RTLアンカーが必要です':'選択アンカーを基準に両ペインを同期します'
  }
  button.onclick=()=>{
    if(!pair)return
    enabled=!enabled
    update()
    if(enabled)align(0)
  }
  update()
  return {
    setPair(left,right){
      const next=left?.valid&&right?.valid?[left,right]:null
      if(pair?.[0]===next?.[0]&&pair?.[1]===next?.[1])return
      pair=next
      if(!pair){enabled=false;expected.clear()}
      update()
    }
  }
}
