export function validateSourceOverview(data,id,hash,lines){
  if(!data||data.artifactId!==id||data.contentHash!==hash||data.lines!==lines||
     data.kind!=='line_byte_density'||!Array.isArray(data.bins)||!data.bins.length||data.bins.length>512)return false
  let next=1
  for(const bin of data.bins){
    if(!Array.isArray(bin)||bin.length!==3)return false
    const [first,end,bytes]=bin
    if(!Number.isSafeInteger(first)||!Number.isSafeInteger(end)||!Number.isSafeInteger(bytes)||
       first!==next||end<=first||end>lines+1||bytes<0)return false
    next=end
  }
  return next===lines+1
}
export function overviewLineAt(fraction,lines){
  return 1+Math.floor(Math.max(0,Math.min(1,fraction))*(lines-1))
}
export function setupCodeMinimap(button,getView,jumpToLine,session){
  const pane=document.getElementById('rtl'), map=document.createElement('div')
  map.className='code-minimap';map.hidden=true
  map.innerHTML='<canvas tabindex="0" role="slider" aria-label="RTL全体のミニマップ" aria-valuemin="1"></canvas><small></small>'
  document.body.append(map)
  const canvas=map.querySelector('canvas'), label=map.querySelector('small')
  const base=document.createElement('canvas'), ink=base.getContext('2d'), ctx=canvas.getContext('2d')
  let enabled=false, frame=0, drawn=null, drag=null, key=null, overview=null, pending=null, failed=false
  function schedule(){if(!frame)frame=requestAnimationFrame(()=>{frame=0;paint()})}
  function rowAt(y){
    const rect=pane.getBoundingClientRect()
    const el=document.elementFromPoint(rect.left+Math.min(80,rect.width/2),y)?.closest('[data-source-line]')
    return el&&pane.contains(el)?Number(el.dataset.sourceLine):null
  }
  function clearRequest(){
    pending?.abort();pending=null;key=null;overview=null;failed=false;drawn=null;drag=null
  }
  function requestOverview(view){
    const id=view.file.id, hash=view.file.hash, next=id+'/'+hash
    if(key===next)return
    clearRequest();key=next
    const controller=new AbortController();pending=controller
    const query=new URLSearchParams({artifact:id,hash})
    fetch('/api/v1/source-overview?'+query,{signal:controller.signal,headers:{'X-SAEL-Session':session()||''}})
      .then(r=>{if(!r.ok)throw Error('overview');return r.json()})
      .then(data=>{
        if(key!==next||controller.signal.aborted)return
        if(!validateSourceOverview(data,id,hash,view.file.lines))throw Error('invalid overview')
        overview=data;drawn=null
      })
      .catch(()=>{if(key===next&&!controller.signal.aborted)failed=true})
      .finally(()=>{if(key===next&&!controller.signal.aborted){pending=null;schedule()}})
  }
  function paint(){
    const view=getView(), rect=pane.getBoundingClientRect()
    const visible=enabled&&view?.rows.length&&view.file.artifactKind==='rtl'&&!view.archiveFile&&rect.width&&rect.height
    map.hidden=!visible;pane.classList.toggle('has-code-minimap',!!visible)
    if(!visible){if(key!==null)clearRequest();return}
    const global=view.file.lines>1000
    if(global)requestOverview(view)
    else if(key!==null)clearRequest()
    const r=pane.getBoundingClientRect(), width=64, height=Math.max(20,Math.floor(r.height)-20)
    Object.assign(map.style,{left:r.right+2+'px',top:r.top+'px',width:width+'px',height:r.height+'px'})
    const scale=Math.min(2,window.devicePixelRatio||1)
    if(canvas.width!==Math.round(width*scale)||canvas.height!==Math.round(height*scale)){
      canvas.width=base.width=Math.round(width*scale);canvas.height=base.height=Math.round(height*scale)
      canvas.style.height=height+'px';drawn=null
    }
    const drawing=global?overview:view
    if(!drawn||drawn.data!==drawing||drawn.scale!==scale){
      ink.setTransform(scale,0,0,scale,0,0);ink.clearRect(0,0,width,height)
      ink.fillStyle=getComputedStyle(pane).color;ink.globalAlpha=.52
      if(global&&overview){
        const density=overview.bins.map(([a,b,n])=>n/(b-a))
        const max=Math.max(1,...density)
        overview.bins.forEach(([a,b],i)=>{
          const y=(a-1)/overview.lines*height, h=(b-a)/overview.lines*height
          ink.fillRect(3,y,Math.max(1,density[i]/max*(width-6)),Math.max(.5,h))
        })
      }else if(!global){
        const step=height/Math.max(1,view.rows.length)
        for(let i=0;i<view.rows.length;i++){
          const text=view.rows[i], indent=Math.min(20,(text.match(/^\s{0,80}/)?.[0].length||0))
          const length=Math.min(75,text.trimEnd().length-indent)
          if(length>0)ink.fillRect(3+indent*.65,i*step,Math.max(1,length*.72),Math.max(.65,Math.min(2,step*.75)))
        }
      }
      ink.globalAlpha=1;drawn={data:drawing,scale}
    }
    const first=global?1:view.first, last=global?view.file.lines:first+view.rows.length-1
    const top=rowAt(r.top+Math.min(35,r.height/3))||view.first
    const bottom=rowAt(r.bottom-3)||Math.min(last,view.first+view.rows.length-1)
    const step=height/Math.max(1,last-first+1)
    ctx.setTransform(scale,0,0,scale,0,0);ctx.clearRect(0,0,width,height);ctx.drawImage(base,0,0,width,height)
    ctx.fillStyle='rgba(80,145,220,.25)';ctx.fillRect(0,(top-first)*step,width,Math.max(3,(bottom-top+1)*step))
    if(drag!==null){ctx.fillStyle='rgba(80,145,220,.8)';ctx.fillRect(0,(drag-first)*step,width,2)}
    canvas.setAttribute('aria-valuemin',String(first));canvas.setAttribute('aria-valuemax',String(last))
    canvas.setAttribute('aria-valuenow',String(drag??top));canvas.setAttribute('aria-valuetext','L'+(drag??top))
    canvas.setAttribute('aria-disabled',String(global&&!overview))
    label.textContent=global?(failed?'概要取得失敗':!overview?'概要読込中':'全体 L1–'+last):first+'–'+last
    canvas.title=global?'RTL全体の行あたりバイト量':'表示範囲'
  }
  function go(line){
    const view=getView();if(!view||canvas.getAttribute('aria-disabled')==='true')return
    const global=view.file.lines>1000
    line=Math.max(1,Math.min(view.file.lines,line))
    if(global){
      Promise.resolve(jumpToLine(view,line)).catch(()=>{})
      return
    }
    line=Math.max(view.first,Math.min(view.first+view.rows.length-1,line))
    let row=pane.querySelector('[data-source-line="'+line+'"]')
    while(row&&!row.getClientRects().length)row=row.previousElementSibling
    if(row?.matches('[data-source-line]'))pane.scrollTop+=row.getBoundingClientRect().top-pane.getBoundingClientRect().top-(pane.firstElementChild?.classList.contains('paging')?pane.firstElementChild.offsetHeight:0)
    schedule()
  }
  function point(event){
    const view=getView();if(!view)return null
    const r=canvas.getBoundingClientRect(), f=(event.clientY-r.top)/Math.max(1,r.height)
    return view.file.lines>1000?overviewLineAt(f,view.file.lines):view.first+overviewLineAt(f,view.rows.length)-1
  }
  canvas.addEventListener('pointerdown',event=>{
    if(canvas.getAttribute('aria-disabled')==='true'||event.button!==0)return
    drag=point(event);canvas.setPointerCapture(event.pointerId);schedule()
  })
  canvas.addEventListener('pointermove',event=>{if(drag!==null){drag=point(event);schedule()}})
  canvas.addEventListener('pointerup',event=>{if(drag!==null){const line=point(event);drag=null;if(line!==null)go(line);schedule()}})
  for(const type of ['pointercancel','lostpointercapture'])canvas.addEventListener(type,()=>{drag=null;schedule()})
  canvas.addEventListener('keydown',event=>{
    const view=getView();if(!view)return
    const line=Number(canvas.getAttribute('aria-valuenow'))||view.first
    const global=view.file.lines>1000
    const targets={ArrowUp:line-1,ArrowDown:line+1,PageUp:line-20,PageDown:line+20,Home:global?1:view.first,End:global?view.file.lines:view.first+view.rows.length-1}
    if(event.key in targets){event.preventDefault();go(targets[event.key])}
  })
  button.onclick=()=>{enabled=!enabled;if(!enabled)clearRequest();button.setAttribute('aria-pressed',String(enabled));schedule()}
  pane.addEventListener('scroll',schedule,{passive:true})
  window.addEventListener('resize',schedule);window.addEventListener('sael:rtl-view',schedule)
  document.getElementById('theme')?.addEventListener('click',()=>{drawn=null;schedule()})
  new ResizeObserver(schedule).observe(pane)
}
