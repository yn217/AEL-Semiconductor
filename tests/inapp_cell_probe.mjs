// Compare adjacent rendered specification cells using real source anchors.
const checks=[]
const find=s=>document.querySelector(s)
const wait=async(test,label)=>{
  const deadline=performance.now()+20000
  while(performance.now()<deadline){
    if(test())return
    await new Promise(resolve=>setTimeout(resolve,50))
  }
  throw Error('Timeout: '+label)
}
const check=(value,label)=>{
  checks.push({check:label,passed:!!value})
  if(!value)throw Error(label)
}
function cell(value){
  return [...document.querySelectorAll('#spec [data-cell-start]')].find(node=>{
    const row=node.closest('[data-source-line]')
    return node.textContent.trim()===value&&row?.textContent.includes('書き込み要求')
  })
}
try{
  await wait(()=>find('#jump option[value="REQ-FIFO-001"]'),'catalog')
  const jump=find('#jump')
  jump.value='REQ-FIFO-001'
  jump.dispatchEvent(new Event('change',{bubbles:true}))
  await wait(()=>cell('wr_en')&&cell('input'),'rendered cells')
  cell('wr_en').click()
  await wait(()=>find('#jump')?.value==='REQ-FIFO-003-B','write cell owner')
  await wait(()=>find('#rtl mark')||find('#independent-rtl-notice:not([hidden])'),'comparison rendered')
  if(!find('#rtl mark')){
    find('#independent-rtl-notice button')?.click()
    await wait(()=>find('#rtl mark'),'linked RTL preview')
  }
  check(!!find('#rtl mark'),'Write cell opens linked RTL')
  check(!find('#status [data-id="REQ-FIFO-003-A"]'),'Adjacent cell owner excluded')
  await wait(()=>cell('input'),'adjacent cell')
  cell('input').dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}))
  await wait(()=>find('#jump')?.value==='REQ-FIFO-003-A','keyboard cell owner')
  check(true,'Keyboard activation opens adjacent cell owner')
}catch(error){checks.push({check:String(error.message),passed:false})}
let snapshotId=null
try{snapshotId=(await (await fetch('/api/snapshot')).json()).snapshotId}catch{}
const result={scope:'Rendered table cell navigation',checks,passed:checks.every(c=>c.passed),
  viewport:[innerWidth,innerHeight],snapshotId}
await fetch('/__probe/result',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(result)})
const status=document.createElement('p')
status.textContent='表セル照合 '+(result.passed?'PASS':'FAIL')
document.querySelector('footer')?.append(status)
