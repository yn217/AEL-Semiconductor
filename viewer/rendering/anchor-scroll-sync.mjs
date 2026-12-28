// Align the start rows of the selected, explicitly identified source anchors.
// The panes may contain different text and line heights, so proportional
// scroll positions are not a reliable correspondence.
import {yieldToEventLoop} from '../services/cooperative-yield.mjs'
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

// Large specification lists must not be scanned during a paint. Resolve their
// file index in slices and notify the caller when the selected file is ready.
export function createScrollAnchorResolver({yieldControl=yieldToEventLoop,onReady=()=>{}}={}){
  const entries=new WeakMap()
  return function resolve(anchors,artifact=null,explicit=null){
    const existing=entries.get(anchors)
    if(existing)existing.wanted=explicit?.valid&&(!artifact||explicit.artifact===artifact)?null:artifact
    if(explicit?.valid&&(!artifact||explicit.artifact===artifact))return explicit
    if(!artifact||anchors.length<1024)return selectedScrollAnchor(anchors,artifact,explicit)
    let entry=entries.get(anchors)
    if(!entry){entry={first:new Map(),cursor:0,pending:false,done:false,overflow:false,extra:new Map()};entries.set(anchors,entry)}
    // A file switch can arrive while an earlier lookup is yielding. Keep the
    // latest request even when it is already cached.
    entry.wanted=artifact
    if(entry.first.has(artifact))return entry.first.get(artifact)
    if(entry.extra.has(artifact))return entry.extra.get(artifact)
    if(!entry.pending&&!entry.done){
      entry.pending=true
      void (async()=>{
        while(entry.cursor<anchors.length){
          await yieldControl()
          if(entry.wanted===null)break
          const end=Math.min(entry.cursor+2048,anchors.length)
          for(;entry.cursor<end;entry.cursor++){
            const anchor=anchors[entry.cursor]
            if(anchor?.valid&&anchor.artifact&&!entry.first.has(anchor.artifact)){
              if(entry.first.size===4096){entry.overflow=true;break}
              entry.first.set(anchor.artifact,anchor)
            }
          }
          if(entry.overflow||entry.first.has(entry.wanted))break
        }
        entry.pending=false;entry.done=entry.overflow||entry.cursor>=anchors.length
        onReady(anchors)
      })().catch(()=>{entries.delete(anchors);entry.pending=false})
    }
    if(entry.pending||!entry.overflow)return null
    entry.pending=true
    const requested=artifact
    void (async()=>{
      let found=null
      // An uncached file may have appeared before the index reached its cap.
      for(let first=0;first<anchors.length;first+=2048){
        await yieldControl()
        if(entry.wanted!==requested){
          entry.pending=false
          onReady(anchors)
          return
        }
        for(let i=first;i<Math.min(first+2048,anchors.length);i++){
          const anchor=anchors[i]
          if(anchor?.valid&&anchor.artifact===requested){found=anchor;break}
        }
        if(found)break
      }
      if(entry.extra.size>=16)entry.extra.delete(entry.extra.keys().next().value)
      entry.extra.set(requested,found);entry.pending=false
      onReady(anchors)
    })().catch(()=>{entry.pending=false})
    return null
  }
}

export function setupAnchorScrollSync(button,panes){
  let pair=null,enabled=false,frame=0,driver=null,waiting=null
  const expected=new Map(), mountedRows=new Map()
  function stopWaiting(){
    waiting?.disconnect()
    waiting=null
  }
  function schedule(from){
    driver=from
    if(!frame)frame=requestAnimationFrame(()=>align(driver))
  }
  function waitForRows(){
    if(waiting||typeof MutationObserver==='undefined')return
    waiting=new MutationObserver(()=>{if(enabled&&pair)schedule(driver??0)})
    for(const pane of panes)waiting.observe(pane,{childList:true,subtree:true,
      attributes:true,attributeFilter:['data-source-line','data-source-artifact','class']})
  }
  function row(pane,anchor){
    if(!anchor?.valid)return null
    const line=anchor.snapshot?.span?.startLine
    if(!Number.isSafeInteger(line)||line<1)return null
    const selector='[data-source-line="'+line+'"][data-source-artifact="'+CSS.escape(anchor.artifact)+'"]'
    let candidate=mountedRows.get(pane)
    // Source windows can replace or recycle rows while a scroll is in flight.
    // Reuse only a row that still belongs to this pane and matches the anchor.
    if(!candidate||!pane.contains(candidate)||!candidate.matches(selector)){
      candidate=pane.querySelector(selector)
      if(candidate)mountedRows.set(pane,candidate);else mountedRows.delete(pane)
    }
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
      waitForRows()
      return
    }
    stopWaiting()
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
    schedule(index)
  }
  const listeners=panes.map((pane,index)=>{
    const listener=()=>scroll(index)
    pane.addEventListener('scroll',listener,{passive:true})
    return listener
  })
  function update(){
    button.disabled=!pair
    button.setAttribute('aria-pressed',String(enabled))
    button.textContent='アンカー同期スクロール'
    button.title=!pair?'選択要求の仕様・RTLアンカーが必要です':'選択アンカーを基準に両ペインを同期します'
  }
  function setEnabled(value){
    if(!pair||enabled===!!value)return
    enabled=!!value
    update()
    if(enabled){driver=0;align(0)}
    else{stopWaiting();expected.clear()}
  }
  button.onclick=()=>setEnabled(!enabled)
  update()
  return {
    get enabled(){return enabled},
    setEnabled,
    dispose(){
      enabled=false;pair=null
      stopWaiting();expected.clear();mountedRows.clear()
      if(frame)cancelAnimationFrame(frame)
      frame=0
      panes.forEach((pane,index)=>pane.removeEventListener('scroll',listeners[index]))
      button.onclick=null
    },
    setPair(left,right){
      const next=left?.valid&&right?.valid?[left,right]:null
      if(pair?.[0]===next?.[0]&&pair?.[1]===next?.[1])return
      pair=next
      stopWaiting();expected.clear();mountedRows.clear()
      if(!pair)enabled=false
      update()
      if(enabled&&pair){driver=0;schedule(0)}
    }
  }
}
