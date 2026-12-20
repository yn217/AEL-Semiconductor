// A bounded overview of the currently loaded source window.
export function setupCodeMinimap(button,getView){
  const pane=document.getElementById('rtl'), map=document.createElement('div')
  map.className='code-minimap';map.hidden=true
  map.innerHTML='<canvas tabindex="0" role="slider" aria-label="表示範囲のミニマップ" aria-valuemin="1"></canvas><small></small>'
  document.body.append(map)
  const canvas=map.querySelector('canvas'), label=map.querySelector('small')
  const base=document.createElement('canvas'), ink=base.getContext('2d'), ctx=canvas.getContext('2d')
  let enabled=false, frame=0, drawn=null, drag=false
  function schedule(){if(!frame)frame=requestAnimationFrame(()=>{frame=0;paint()})}
  function rowAt(y){
    const rect=pane.getBoundingClientRect()
    const el=document.elementFromPoint(rect.left+Math.min(80,rect.width/2),y)?.closest('[data-source-line]')
    return el&&pane.contains(el)?Number(el.dataset.sourceLine):null
  }
  function paint(){
    const view=getView(), rect=pane.getBoundingClientRect()
    const visible=enabled&&view?.rows.length&&view.file.artifactKind==='rtl'&&!view.archiveFile&&rect.width&&rect.height
    map.hidden=!visible
    pane.classList.toggle('has-code-minimap',!!visible)
    if(!visible)return
    const r=pane.getBoundingClientRect(), width=64, height=Math.max(20,Math.floor(r.height)-20)
    Object.assign(map.style,{left:r.right+2+'px',top:r.top+'px',width:width+'px',height:r.height+'px'})
    const scale=Math.min(2,window.devicePixelRatio||1)
    if(canvas.width!==Math.round(width*scale)||canvas.height!==Math.round(height*scale)){
      canvas.width=base.width=Math.round(width*scale);canvas.height=base.height=Math.round(height*scale)
      canvas.style.height=height+'px';drawn=null
    }
    if(!drawn||drawn.view!==view||drawn.scale!==scale){
      ink.setTransform(scale,0,0,scale,0,0);ink.clearRect(0,0,width,height)
      ink.fillStyle=getComputedStyle(pane).color;ink.globalAlpha=.52
      const step=height/Math.max(1,view.rows.length)
      for(let i=0;i<view.rows.length;i++){
        const text=view.rows[i], indent=Math.min(20,(text.match(/^\s{0,80}/)?.[0].length||0))
        const length=Math.min(75,text.trimEnd().length-indent)
        if(length>0)ink.fillRect(3+indent*.65,i*step,Math.max(1,length*.72),Math.max(.65,Math.min(2,step*.75)))
      }
      ink.globalAlpha=1;drawn={view,scale}
    }
    const first=view.first, last=first+view.rows.length-1
    const top=rowAt(r.top+Math.min(35,r.height/3))||first
    const bottom=rowAt(r.bottom-3)||last
    const step=height/Math.max(1,view.rows.length)
    ctx.setTransform(scale,0,0,scale,0,0);ctx.clearRect(0,0,width,height);ctx.drawImage(base,0,0,width,height)
    ctx.fillStyle='rgba(80,145,220,.25)';ctx.fillRect(0,(top-first)*step,width,Math.max(3,(bottom-top+1)*step))
    canvas.setAttribute('aria-valuemin',String(first));canvas.setAttribute('aria-valuemax',String(last))
    canvas.setAttribute('aria-valuenow',String(top));canvas.setAttribute('aria-valuetext','L'+top)
    label.textContent=first+'–'+last
  }
  function go(line){
    const view=getView();if(!view)return
    line=Math.max(view.first,Math.min(view.first+view.rows.length-1,line))
    let row=pane.querySelector('[data-source-line="'+line+'"]')
    while(row&&!row.getClientRects().length)row=row.previousElementSibling
    if(row?.matches('[data-source-line]'))pane.scrollTop+=row.getBoundingClientRect().top-pane.getBoundingClientRect().top-(pane.firstElementChild?.classList.contains('paging')?pane.firstElementChild.offsetHeight:0)
    schedule()
  }
  function point(event){
    const view=getView();if(!view)return
    const r=canvas.getBoundingClientRect()
    go(view.first+Math.floor(Math.max(0,Math.min(.999,(event.clientY-r.top)/r.height))*view.rows.length))
  }
  canvas.addEventListener('pointerdown',event=>{drag=true;canvas.setPointerCapture(event.pointerId);point(event)})
  canvas.addEventListener('pointermove',event=>{if(drag)point(event)})
  for(const type of ['pointerup','pointercancel','lostpointercapture'])canvas.addEventListener(type,()=>{drag=false})
  canvas.addEventListener('keydown',event=>{
    const view=getView();if(!view)return
    const line=Number(canvas.getAttribute('aria-valuenow'))||view.first
    const targets={ArrowUp:line-1,ArrowDown:line+1,PageUp:line-20,PageDown:line+20,Home:view.first,End:view.first+view.rows.length-1}
    if(event.key in targets){event.preventDefault();go(targets[event.key])}
  })
  button.onclick=()=>{enabled=!enabled;button.setAttribute('aria-pressed',String(enabled));schedule()}
  pane.addEventListener('scroll',schedule,{passive:true})
  window.addEventListener('resize',schedule);window.addEventListener('sael:rtl-view',schedule)
  document.getElementById('theme')?.addEventListener('click',()=>{drawn=null;schedule()})
  new ResizeObserver(schedule).observe(pane)
}
