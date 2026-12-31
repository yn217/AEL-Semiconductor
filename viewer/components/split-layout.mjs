import {threePaneLayout,PANE_MINIMUM,THREE_PANE_WEIGHTS} from './multi-pane.mjs'
import {createLayoutSaver} from '../state/workspace-layout.mjs'
// The ratio describes the specification pane even when the panes are swapped.
export function splitGeometry(width, paddingLeft, paddingRight, divider, ratio, minimumRight=360){
  const available=Math.max(0,width-paddingLeft-paddingRight-divider)
  if(available<360+minimumRight)return {available,ratio,pixels:null,min:0,max:100}
  const min=360/available*100, max=100-minimumRight/available*100
  const bounded=Math.max(min,Math.min(max,ratio))
  return {available,ratio:bounded,pixels:available*bounded/100,min,max}
}

export function pointerRatio(rect, paddingLeft, paddingRight, divider, x, swapped){
  const available=rect.width-paddingLeft-paddingRight-divider
  if(available<=0)return 45
  const distance=swapped?rect.right-paddingRight-x-divider/2:x-rect.left-paddingLeft-divider/2
  return 100*distance/available
}

export function stackedGeometry(height, paddingTop, paddingBottom, divider, ratio){
  const available=Math.max(0,height-paddingTop-paddingBottom-divider)
  if(available<240)return {available,ratio,pixels:null,min:0,max:100}
  const min=120/available*100, max=100-min, bounded=Math.max(min,Math.min(max,ratio))
  return {available,ratio:bounded,pixels:available*bounded/100,min,max}
}

export function stackedPointerRatio(rect,top,bottom,divider,y,swapped){
  const available=rect.height-top-bottom-divider
  if(available<=0)return 45
  return 100*(swapped?rect.bottom-bottom-y-divider/2:y-rect.top-top-divider/2)/available
}

// Use the actual comparison pane width, including navigator and splitter
// changes, to keep both RTL and verification readable.
export function compareInline(width){return width>=620}
export function threePaneAvailable(width,height){return threePaneLayout(width).mode==='three'&&height>=360}

export function compareRatio(width,ratio,minLeft=260,minRight=220){
  const available=Math.max(1,width-8), min=minLeft/available*100, max=100-minRight/available*100
  return {min,max,ratio:Math.max(min,Math.min(max,ratio))}
}

export function setupCompareLayout(pane,storageKey='sael:compare-ratio'){
  let splitter=pane.querySelector?.('#compare-splitter')
  if(!splitter&&pane.querySelector){
    splitter=document.createElement('div')
    splitter.id='compare-splitter';splitter.tabIndex=0
    splitter.setAttribute('role','separator')
    splitter.setAttribute('aria-orientation','vertical')
    splitter.setAttribute('aria-label','RTL と検証パタンの幅')
    pane.insertBefore(splitter,pane.querySelector('#compare-patterns'))
  }
  let preferred=60, width=0, drag=null, frame=0, threePreferred=null
  const three=()=>pane.parentElement?.classList.contains('three-pane')===true
  const bounds=(w,r)=>three()?compareRatio(w,r,PANE_MINIMUM,PANE_MINIMUM):compareRatio(w,r)
  const value=()=>three()?(threePreferred??100*THREE_PANE_WEIGHTS.rtl/(THREE_PANE_WEIGHTS.rtl+THREE_PANE_WEIGHTS.pattern)):preferred
  const store=r=>{if(three())threePreferred=r;else preferred=r}
  try{
    const saved=Number(localStorage.getItem(storageKey))
    if(saved>=1&&saved<=99)preferred=saved
    const savedThree=Number(localStorage.getItem(storageKey+':three'))
    if(savedThree>=1&&savedThree<=99)threePreferred=savedThree
  }catch{}
  function apply(){
    if(!splitter||!compareInline(width))return
    const {min,max,ratio}=bounds(width,value())
    pane.style.setProperty('--compare-rtl',ratio+'fr')
    pane.style.setProperty('--compare-pattern',(100-ratio)+'fr')
    splitter.setAttribute('aria-valuemin',String(Math.round(min)))
    splitter.setAttribute('aria-valuemax',String(Math.round(max)))
    splitter.setAttribute('aria-valuenow',String(Math.round(ratio)))
    splitter.setAttribute('aria-valuetext','RTL '+Math.round(ratio)+'%')
  }
  function save(){
    try{
      localStorage.setItem(storageKey,String(preferred))
      if(threePreferred!==null)localStorage.setItem(storageKey+':three',String(threePreferred))
    }catch{}
  }
  function move(){
    frame=0
    if(!drag||drag.x===null)return
    store(bounds(width,100*(drag.x-drag.left)/(width-8)).ratio)
    drag.x=null;apply()
  }
  splitter?.addEventListener('pointerdown',event=>{
    if(event.button!==0)return
    event.preventDefault()
    drag={id:event.pointerId,left:pane.getBoundingClientRect().left,x:null}
    splitter.setPointerCapture(event.pointerId)
  })
  splitter?.addEventListener('pointermove',event=>{
    if(!drag||drag.id!==event.pointerId)return
    drag.x=event.clientX-4
    if(!frame)frame=requestAnimationFrame(move)
  })
  function finish(event){
    if(!drag||drag.id!==event.pointerId)return
    if(frame)cancelAnimationFrame(frame)
    move();drag=null;save()
  }
  for(const event of ['pointerup','pointercancel','lostpointercapture'])splitter?.addEventListener(event,finish)
  splitter?.addEventListener('keydown',event=>{
    if(!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return
    event.preventDefault()
    const {min,max,ratio}=bounds(width,value())
    const next=event.key==='Home'?min:event.key==='End'?max:ratio+(event.key==='ArrowRight'?1:-1)
    store(bounds(width,next).ratio);apply();save()
  })
  const observer=new ResizeObserver(entries=>{
    width=entries[0].contentRect.width
    const inline=compareInline(width)
    if(pane.dataset.compareInline!==String(inline))pane.dataset.compareInline=String(inline)
    apply()
  })
  observer.observe(pane)
  window.addEventListener?.('sael:split-settled',apply)
  return observer
}

export function setupSplitLayout(workspace, splitter, key, orientationButton=null){
  let preferred=45
  let stacked=false
  let beforePreset=null
  let drag=null, dragFrame=0
  splitter.setAttribute('role','separator')
  splitter.setAttribute('tabindex','0')
  const saver=createLayoutSaver({setItem:(k,v)=>localStorage.setItem(k,v)},
    detail=>window.dispatchEvent(new CustomEvent('sael:layout-save-failed',{detail})))
  try{
    const stored=localStorage.getItem(key)
    if(stored!==null&&Number.isFinite(Number(stored))&&Number(stored)>0&&Number(stored)<100)
      preferred=Number(stored)
  }catch{}
  function restoreRatio(){
    try{
      const stored=localStorage.getItem(stacked?key+':stacked-ratio':key)
      preferred=stored!==null&&Number.isFinite(Number(stored))&&Number(stored)>0&&Number(stored)<100?Number(stored):45
    }catch{preferred=45}
  }
  try{stacked=localStorage.getItem(key+':orientation')==='stacked'}catch{}
  if(stacked)restoreRatio()
  function applyOrientation(){
    workspace.classList.toggle('stacked',stacked)
    splitter.setAttribute('aria-orientation',stacked?'horizontal':'vertical')
    if(orientationButton){
      orientationButton.setAttribute('aria-pressed',String(stacked))
      orientationButton.textContent=stacked?'左右分割':'上下分割'
    }
    window.dispatchEvent(new Event('sael:split-orientation'))
  }
  function setOrientation(value,save=false){
    if(stacked===value)return
    stacked=value
    if(save)try{localStorage.setItem(key+':orientation',stacked?'stacked':'side')}catch{}
    restoreRatio()
    applyOrientation();render()
    window.dispatchEvent(new Event('sael:split-settled'))
  }
  orientationButton?.addEventListener('click',()=>setOrientation(!stacked,true))
  function measure(){
    const style=getComputedStyle(workspace)
    if(stacked){
      return {rect:workspace.getBoundingClientRect(),left:parseFloat(style.paddingTop)||0,
        right:parseFloat(style.paddingBottom)||0,divider:splitter.getBoundingClientRect().height||20}
    }
    const left=parseFloat(style.paddingLeft)||0, right=parseFloat(style.paddingRight)||0
    const divider=splitter.getBoundingClientRect().width||28
    return {rect:workspace.getBoundingClientRect(),left,right,divider}
  }
  function render(){
    const {rect,left,right,divider}=drag?.geometry||measure()
    if(orientationButton)orientationButton.disabled=!stacked&&rect.height<272
    const geometry=stacked?stackedGeometry(rect.height,left,right,divider,preferred):
      splitGeometry(rect.width,left,right,divider,preferred,beforePreset?730:360)
    if(geometry.pixels===null){
      if(stacked)workspace.style.setProperty('--top','50%')
      return
    }
    workspace.style.setProperty(stacked?'--top':'--left',geometry.pixels+'px')
    splitter.value=String(Math.round(geometry.ratio))
    splitter.setAttribute('aria-valuemin',String(Math.round(geometry.min)))
    splitter.setAttribute('aria-valuemax',String(Math.round(geometry.max)))
    splitter.setAttribute('aria-valuenow',String(Math.round(geometry.ratio)))
    splitter.setAttribute('aria-valuetext',Math.round(geometry.ratio)+'%')
  }
  function set(value,save=false){
    preferred=Math.max(1,Math.min(99,Number(value)||45))
    const {rect,left,right,divider}=drag?.geometry||measure()
    const geometry=stacked?stackedGeometry(rect.height,left,right,divider,preferred):
      splitGeometry(rect.width,left,right,divider,preferred,beforePreset?730:360)
    if(geometry.pixels!==null)preferred=geometry.ratio
    render()
    if(save&&!beforePreset){
      saver.schedule(stacked?key+':stacked-ratio':key,preferred)
      if(save!=='debounce')saver.flush()
    }
    if(save)window.dispatchEvent(new Event('sael:split-settled'))
  }
  splitter.addEventListener('pointerdown',event=>{
    window.dispatchEvent(new Event('sael:split-start'))
    event.preventDefault();splitter.setPointerCapture(event.pointerId)
    drag={id:event.pointerId,geometry:measure(),swapped:workspace.classList.contains('swapped'),position:null}
  })
  function applyDrag(){
    dragFrame=0
    if(!drag||drag.position===null)return
    const {rect,left,right,divider}=drag.geometry
    const position=drag.position
    drag.position=null
    set(stacked?stackedPointerRatio(rect,left,right,divider,position,drag.swapped):
      pointerRatio(rect,left,right,divider,position,drag.swapped))
  }
  splitter.addEventListener('pointermove',event=>{
    if(!drag||drag.id!==event.pointerId||!splitter.hasPointerCapture(event.pointerId))return
    drag.position=stacked?event.clientY:event.clientX
    if(!dragFrame)dragFrame=requestAnimationFrame(applyDrag)
  })
  function finishDrag(event){
    if(!drag||drag.id!==event.pointerId)return
    if(dragFrame)cancelAnimationFrame(dragFrame)
    applyDrag()
    drag=null
    set(preferred,true)
  }
  splitter.addEventListener('pointerup',finishDrag)
  splitter.addEventListener('pointercancel',finishDrag)
  splitter.addEventListener('lostpointercapture',finishDrag)
  splitter.addEventListener('dblclick',()=>set(50,true))
  splitter.addEventListener('keydown',event=>{
    if(event.isComposing||event.keyCode===229||event.altKey||event.ctrlKey||event.metaKey)return
    const directions=stacked?['ArrowUp','ArrowDown']:['ArrowLeft','ArrowRight']
    if(![...directions,'Home','End'].includes(event.key))return
    event.preventDefault()
    if(event.key==='Home'||event.key==='End'){
      const attr=event.key==='Home'?'aria-valuemin':'aria-valuemax'
      set(Number(splitter.getAttribute(attr)),'debounce');return
    }
    const direction=(['ArrowRight','ArrowDown'].includes(event.key)?1:-1)*(workspace.classList.contains('swapped')?-1:1)
    set(preferred+direction,'debounce')
  })
  splitter.addEventListener('input',()=>set(splitter.value,'debounce'))
  const observer=new ResizeObserver(()=>{
    if(drag)drag.geometry=measure()
    render()
  })
  observer.observe(workspace)
  window.addEventListener?.('sael:split-measure',()=>{
    if(drag)drag.geometry=measure()
    render()
  })
  applyOrientation()
  render()
  return {
    isStacked(){return stacked},
    getState(){return {ratio:preferred,stacked}},
    setRatio(value){set(value,false)},
    flushSave:saver.flush,
    setOrientation,
    setThreePane(enabled){
      if(enabled&&!beforePreset){
        beforePreset={stacked,preferred}
        stacked=false;preferred=40
      }else if(!enabled&&beforePreset){
        ;({stacked,preferred}=beforePreset)
        beforePreset=null
      }else return
      applyOrientation();render()
      window.dispatchEvent(new Event('sael:split-settled'))
    }
  }
}
