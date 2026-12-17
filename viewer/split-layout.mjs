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

// Use the actual comparison pane width, including navigator and splitter
// changes, to keep both RTL and verification readable.
export function compareInline(width){return width>=620}

export function setupCompareLayout(pane){
  const observer=new ResizeObserver(entries=>{
    const inline=compareInline(entries[0].contentRect.width)
    if(pane.dataset.compareInline!==String(inline))pane.dataset.compareInline=String(inline)
  })
  observer.observe(pane)
  return observer
}

export function setupSplitLayout(workspace, splitter, key){
  let preferred=45
  try{
    const stored=localStorage.getItem(key)
    if(stored!==null&&Number.isFinite(Number(stored))&&Number(stored)>0&&Number(stored)<100)
      preferred=Number(stored)
  }catch{}
  function measure(){
    const style=getComputedStyle(workspace)
    const left=parseFloat(style.paddingLeft)||0, right=parseFloat(style.paddingRight)||0
    const divider=splitter.getBoundingClientRect().width||28
    return {rect:workspace.getBoundingClientRect(),left,right,divider}
  }
  function render(){
    const {rect,left,right,divider}=measure()
    const geometry=splitGeometry(rect.width,left,right,divider,preferred)
    if(geometry.pixels===null)return
    workspace.style.setProperty('--left',geometry.pixels+'px')
    splitter.value=String(Math.round(geometry.ratio))
    splitter.setAttribute('aria-valuetext',Math.round(geometry.ratio)+'%')
  }
  function set(value,save=false){
    preferred=Math.max(1,Math.min(99,Number(value)||45))
    const {rect,left,right,divider}=measure()
    const geometry=splitGeometry(rect.width,left,right,divider,preferred)
    if(geometry.pixels!==null)preferred=geometry.ratio
    render()
    if(save)try{localStorage.setItem(key,String(preferred))}catch{}
  }
  splitter.addEventListener('pointerdown',event=>{
    event.preventDefault();splitter.setPointerCapture(event.pointerId)
  })
  splitter.addEventListener('pointermove',event=>{
    if(!splitter.hasPointerCapture(event.pointerId))return
    const {rect,left,right,divider}=measure()
    set(pointerRatio(rect,left,right,divider,event.clientX,workspace.classList.contains('swapped')))
  })
  splitter.addEventListener('pointerup',()=>set(preferred,true))
  splitter.addEventListener('pointercancel',()=>set(preferred,true))
  splitter.addEventListener('dblclick',()=>set(50,true))
  splitter.addEventListener('keydown',event=>{
    if(!['ArrowLeft','ArrowRight'].includes(event.key))return
    event.preventDefault()
    const direction=(event.key==='ArrowRight'?1:-1)*(workspace.classList.contains('swapped')?-1:1)
    set(preferred+direction,true)
  })
  splitter.addEventListener('input',()=>set(splitter.value,true))
  const observer=new ResizeObserver(render)
  observer.observe(workspace)
  render()
}
