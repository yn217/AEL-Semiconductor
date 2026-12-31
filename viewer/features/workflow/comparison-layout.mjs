// Resize only the adjacent panes, preserving their combined size.
export function resizeAdjacent(sizes,index,delta,minimum){
  if(!Array.isArray(sizes)||index<0||index+1>=sizes.length||
    sizes.some(n=>!Number.isFinite(n)||n<=0)||!Number.isFinite(delta))return sizes
  const total=sizes[index]+sizes[index+1], min=Math.min(Math.max(0,minimum),total/2)
  const first=Math.max(min,Math.min(total-min,sizes[index]+delta))
  return sizes.map((size,i)=>i===index?first:i===index+1?total-first:size)
}

// Layout controls preserve the actual panes and their scroll positions.
export function mountComparisonLayout(doc, host, panes, {labels=['左右分割','上下分割'], initial='horizontal', onChange=()=>{}, layoutKey=null}={}){
  let split=initial
  const controls=doc.createElement('nav')
  controls.setAttribute('aria-label','比較ペインの配置')
  const buttons=[]
  const handles=[], dimensions={horizontal:null,vertical:null}
  const storageKey=layoutKey?'sael:comparison-size:'+layoutKey+':'+panes.length:null
  if(storageKey)try{
    const saved=JSON.parse(globalThis.sessionStorage.getItem(storageKey)||'null')
    for(const mode of ['horizontal','vertical']){
      const values=saved?.[mode]
      if(Array.isArray(values)&&values.length===panes.length&&values.every(n=>Number.isFinite(n)&&n>0&&n<=100000))
        dimensions[mode]=values
    }
  }catch{}
  function measure(){
    return panes.map(p=>{
      const rect=p.getBoundingClientRect()
      return split==='horizontal'?rect.width:rect.height
    })
  }
  function applySizes(){
    const sizes=dimensions[split]
    if(split==='horizontal'){
      host.style.gridTemplateColumns=sizes?sizes.map(n=>'minmax(0,'+n+'fr)').join(' 8px '):
        panes.map(()=> 'minmax(0,1fr)').join(' 8px ')
      host.style.gridTemplateRows=''
      for(const pane of panes){pane.style.height='';pane.style.minHeight='';pane.style.maxHeight='55vh'}
    }else{
      host.style.gridTemplateColumns='minmax(0,1fr)'
      host.style.gridTemplateRows=sizes?sizes.map(n=>n+'px').join(' 8px '):''
      for(const [i,pane] of panes.entries()){
        pane.style.height=sizes?sizes[i]+'px':''
        pane.style.minHeight=sizes?'80px':'160px'
        pane.style.maxHeight=sizes?sizes[i]+'px':'55vh'
      }
    }
    for(const [i,handle] of handles.entries()){
      handle.setAttribute('aria-orientation',split==='horizontal'?'vertical':'horizontal')
      handle.setAttribute('aria-valuemin','0');handle.setAttribute('aria-valuemax','100')
      handle.setAttribute('aria-valuenow',sizes?String(Math.round(100*sizes[i]/(sizes[i]+sizes[i+1]))):'50')
    }
  }
  function resize(index,start,delta){
    const sizes=resizeAdjacent(start,index,delta,split==='horizontal'?280:80)
    if(!sizes||sizes.some(n=>!Number.isFinite(n)||n<=0))return
    dimensions[split]=sizes;applySizes()
    if(storageKey)try{globalThis.sessionStorage.setItem(storageKey,JSON.stringify(dimensions))}catch{}
  }
  function resetSizes(){
    dimensions[split]=null;applySizes()
    if(storageKey)try{globalThis.sessionStorage.setItem(storageKey,JSON.stringify(dimensions))}catch{}
  }
  // Older embedded renderers may only provide basic DOM operations.
  if(host.insertBefore&&panes.every(p=>p.getBoundingClientRect)){
    for(let i=0;i<panes.length-1;i++){
      const handle=doc.createElement('div')
      handle.tabIndex=0;handle.setAttribute('role','separator')
      handle.setAttribute('aria-label','比較ペイン '+(i+1)+' と '+(i+2)+' の境界')
      handle.title='ドラッグまたは矢印キーで調整、ダブルクリックまたは Home で均等に戻す'
      handle.style.cssText='touch-action:none;outline-offset:-2px;background:var(--line,GrayText);border-radius:3px;min-height:8px;min-width:8px'
      let drag=null
      const coordinate=e=>split==='horizontal'?e.clientX:e.clientY
      handle.onpointerdown=e=>{
        if(e.button!==0)return
        drag={id:e.pointerId,start:coordinate(e),sizes:measure(),mode:split}
        handle.setPointerCapture(e.pointerId);e.preventDefault()
      }
      handle.onpointermove=e=>{
        if(drag&&drag.id===e.pointerId&&drag.mode===split)resize(i,drag.sizes,coordinate(e)-drag.start)
      }
      handle.onlostpointercapture=()=>{drag=null}
      handle.onpointerup=e=>{if(drag?.id===e.pointerId){drag=null;handle.releasePointerCapture(e.pointerId)}}
      handle.ondblclick=resetSizes
      handle.onkeydown=e=>{
        if(e.isComposing||e.ctrlKey||e.metaKey||e.altKey)return
        if(e.key==='Home'){e.preventDefault();resetSizes();return}
        const minus=split==='horizontal'?'ArrowLeft':'ArrowUp',plus=split==='horizontal'?'ArrowRight':'ArrowDown'
        if(e.key!==minus&&e.key!==plus)return
        e.preventDefault();resize(i,measure(),(e.key===minus?-1:1)*(e.shiftKey?48:16))
      }
      host.insertBefore(handle,panes[i+1]);handles.push(handle)
    }
  }
  function arrange(value){
    split=value
    host.dataset.split=value
    host.style.display='grid'
    if(handles.length)applySizes()
    else host.style.gridTemplateColumns=value==='horizontal'?'repeat('+panes.length+',minmax(0,1fr))':'minmax(0,1fr)'
    host.style.gap=handles.length?'0.25rem':'0.75rem'
    for(const pane of panes){
      pane.style.minWidth='0'
      if(!handles.length)pane.style.maxHeight='55vh'
      pane.style.overflow='auto'
    }
    buttons.forEach(([button,mode])=>button.setAttribute('aria-pressed',String(mode===value)))
  }
  for(const [i,mode] of ['horizontal','vertical'].entries()){
    const button=doc.createElement('button')
    button.type='button';button.textContent=labels[i]
    button.onclick=()=>{arrange(mode);onChange(mode)}
    buttons.push([button,mode]);controls.append(button)
  }
  host.before(controls)
  arrange(split)
  return {controls,get split(){return split},arrange}
}

// Keyboard shortcuts must leave text entry and IME composition alone.
export function workflowStep(event,index,length){
  if(event.isComposing||event.keyCode===229||event.ctrlKey||event.metaKey||event.altKey||!length)return null
  if(event.key==='ArrowUp')return Math.max(0,index-1)
  if(event.key==='ArrowDown')return Math.min(length-1,index+1)
  if(event.key==='Home')return 0
  if(event.key==='End')return length-1
  return null
}
