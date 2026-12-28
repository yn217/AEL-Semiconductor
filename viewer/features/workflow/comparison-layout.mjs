// Layout controls preserve the actual panes and their scroll positions.
export function mountComparisonLayout(doc, host, panes, {labels=['左右分割','上下分割'], initial='horizontal', onChange=()=>{}}={}){
  let split=initial
  const controls=doc.createElement('nav')
  controls.setAttribute('aria-label','比較ペインの配置')
  const buttons=[]
  function arrange(value){
    split=value
    host.dataset.split=value
    host.style.display='grid'
    host.style.gridTemplateColumns=value==='horizontal'?'repeat('+panes.length+',minmax(0,1fr))':'minmax(0,1fr)'
    host.style.gap='0.75rem'
    for(const pane of panes){
      pane.style.minWidth='0'
      pane.style.maxHeight='55vh'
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
