// The ratio describes the specification pane even when the panes are swapped.
export function splitGeometry(width, paddingLeft, paddingRight, divider, ratio){
  const available=Math.max(0,width-paddingLeft-paddingRight-divider)
  if(available<720)return {available,ratio,pixels:null,min:0,max:100}
  const min=360/available*100, max=100-min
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
export function threePaneAvailable(width,height){return width>=2560&&height>=1440}

export function setupCompareLayout(pane){
  const observer=new ResizeObserver(entries=>{
    const inline=compareInline(entries[0].contentRect.width)
    if(pane.dataset.compareInline!==String(inline))pane.dataset.compareInline=String(inline)
  })
  observer.observe(pane)
  return observer
}

export function setupSplitLayout(workspace, splitter, key, orientationButton=null){
  let preferred=45
  let stacked=false
  let beforePreset=null
  let drag=null, dragFrame=0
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
    splitter.setAttribute('aria-orientation',stacked?'vertical':'horizontal')
    if(orientationButton){
      orientationButton.setAttribute('aria-pressed',String(stacked))
      orientationButton.textContent=stacked?'左右分割':'上下分割'
    }
    window.dispatchEvent(new Event('sael:split-orientation'))
  }
  orientationButton?.addEventListener('click',()=>{
    stacked=!stacked
    try{localStorage.setItem(key+':orientation',stacked?'stacked':'side')}catch{}
    restoreRatio()
    applyOrientation();render()
    window.dispatchEvent(new Event('sael:split-settled'))
  })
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
      splitGeometry(rect.width,left,right,divider,preferred)
    if(geometry.pixels===null){
      if(stacked)workspace.style.setProperty('--top','50%')
      return
    }
    workspace.style.setProperty(stacked?'--top':'--left',geometry.pixels+'px')
    splitter.value=String(Math.round(geometry.ratio))
    splitter.setAttribute('aria-valuetext',Math.round(geometry.ratio)+'%')
  }
  function set(value,save=false){
    preferred=Math.max(1,Math.min(99,Number(value)||45))
    const {rect,left,right,divider}=drag?.geometry||measure()
    const geometry=stacked?stackedGeometry(rect.height,left,right,divider,preferred):
      splitGeometry(rect.width,left,right,divider,preferred)
    if(geometry.pixels!==null)preferred=geometry.ratio
    render()
    if(save&&!beforePreset)try{localStorage.setItem(stacked?key+':stacked-ratio':key,String(preferred))}catch{}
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
    if(!(stacked?['ArrowUp','ArrowDown']:['ArrowLeft','ArrowRight']).includes(event.key))return
    event.preventDefault()
    const direction=(['ArrowRight','ArrowDown'].includes(event.key)?1:-1)*(workspace.classList.contains('swapped')?-1:1)
    set(preferred+direction,true)
  })
  splitter.addEventListener('input',()=>set(splitter.value,true))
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
