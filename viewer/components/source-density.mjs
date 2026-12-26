// Text size changes preserve the first visible source line in each comparison pane.
export function setupSourceDensity(host,{project,profile}){
  const label=document.createElement('label');label.textContent='原文の文字サイズ '
  const select=document.createElement('select');select.setAttribute('aria-label','原文の文字サイズ')
  const sizes=['small','normal','large','xlarge']
  for(const [value,text] of [['small','小'],['normal','標準'],['large','大'],['xlarge','特大']])
    select.add(new Option(text,value))
  const key='sael:source-size:'+project+':'+profile
  function apply(size){
    const positions=[]
    for(const id of ['spec','rtl']){
      const pane=document.getElementById(id)
      if(!pane||!pane.getClientRects().length)continue
      const top=pane.getBoundingClientRect().top
      const row=[...pane.querySelectorAll('[data-source-line]')].find(n=>n.getBoundingClientRect().bottom>top+1)
      if(row)positions.push({pane,row,offset:row.getBoundingClientRect().top-top,x:pane.scrollLeft})
    }
    document.body.dataset.sourceSize=size
    for(const {pane,row,offset,x} of positions){
      pane.scrollTop+=row.getBoundingClientRect().top-pane.getBoundingClientRect().top-offset
      pane.scrollLeft=x
    }
    select.value=size
  }
  let initial='normal'
  try{const saved=localStorage.getItem(key);if(sizes.includes(saved))initial=saved}catch{}
  apply(initial)
  select.onchange=()=>{apply(select.value);try{localStorage.setItem(key,select.value)}catch{}}
  label.append(select);host.append(label)
}
