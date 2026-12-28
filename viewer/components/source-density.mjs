// Text size changes preserve the first visible source line in each comparison pane.
export function setupSourceDensity(host,{project,profile}){
  const label=document.createElement('label');label.textContent='原文の文字サイズ '
  const select=document.createElement('select');select.setAttribute('aria-label','原文の文字サイズ')
  const sizes=['small','normal','large','xlarge']
  for(const [value,text] of [['small','小'],['normal','標準'],['large','大'],['xlarge','特大']])
    select.add(new Option(text,value))
  const key='sael:source-size:'+project+':'+profile
  function preserveSourcePosition(change){
    const positions=[]
    for(const id of ['spec','rtl','verification']){
      const pane=document.getElementById(id)
      if(!pane||!pane.getClientRects().length)continue
      const top=pane.getBoundingClientRect().top
      const row=[...pane.querySelectorAll('[data-source-line]')].find(n=>n.getBoundingClientRect().bottom>top+1)
      if(row)positions.push({pane,row,offset:row.getBoundingClientRect().top-top,x:pane.scrollLeft})
    }
    change()
    for(const {pane,row,offset,x} of positions){
      if(!row.isConnected)continue
      pane.scrollTop+=row.getBoundingClientRect().top-pane.getBoundingClientRect().top-offset
      pane.scrollLeft=x
    }
  }
  function apply(size){
    preserveSourcePosition(()=>{document.body.dataset.sourceSize=size})
    select.value=size
  }
  let initial='normal'
  try{const saved=localStorage.getItem(key);if(sizes.includes(saved))initial=saved}catch{}
  apply(initial)
  select.onchange=()=>{apply(select.value);try{localStorage.setItem(key,select.value)}catch{}}
  label.append(select);host.append(label)
  // Workbench density is independent of source text size.
  const densityLabel=document.createElement('label');densityLabel.textContent='操作密度 '
  const density=document.createElement('select');density.setAttribute('aria-label','操作密度')
  const densities=['compact','normal','comfortable']
  for(const [value,text] of [['compact','高密度'],['normal','標準'],['comfortable','ゆったり']])
    density.add(new Option(text,value))
  const densityKey='sael:ui-density:'+project+':'+profile
  function applyDensity(value){
    preserveSourcePosition(()=>{document.body.dataset.density=value})
    density.value=value
  }
  let initialDensity='normal'
  try{const saved=localStorage.getItem(densityKey);if(densities.includes(saved))initialDensity=saved}catch{}
  applyDensity(initialDensity)
  density.onchange=()=>{if(!densities.includes(density.value))return
    applyDensity(density.value);try{localStorage.setItem(densityKey,density.value)}catch{}}
  densityLabel.append(density);host.append(densityLabel)
}
