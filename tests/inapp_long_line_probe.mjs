const checks=[]
const find=s=>document.querySelector(s)
async function wait(test,label){
  const end=performance.now()+30000
  while(performance.now()<end){
    if(test())return
    await new Promise(resolve=>setTimeout(resolve,50))
  }
  throw Error('Timeout: '+label)
}
function check(value,label){checks.push({check:label,passed:!!value});if(!value)throw Error(label)}
try{
  await wait(()=>[...document.querySelectorAll('button')].find(b=>b.textContent==='原文棚卸し'),'inventory command')
  ;[...document.querySelectorAll('button')].find(b=>b.textContent==='原文棚卸し').click()
  await wait(()=>find('[data-state]'),'inventory')
  const filter=find('[data-state]');filter.value='unprocessed';filter.dispatchEvent(new Event('change'))
  const longRow=()=>[...document.querySelectorAll('dialog[open] tbody tr')].find(r=>r.textContent.includes('未解析の長い行'))
  await wait(()=>longRow()||!find('dialog[open] [data-next]')?.disabled,'first page')
  if(!longRow())find('dialog[open] [data-next]').click()
  await wait(longRow,'long row')
  check(longRow().textContent.includes('構造要確認'),'Opaque line remains unprocessed')
  longRow().querySelector('button').click()
  await wait(()=>find('#spec [data-column-line="81"]'),'source line')
  check(!!find('#spec [data-source-line="81"]'),'Source jump renders long line')
  const excerpt=find('#spec [data-source-line="81"] .source-line-excerpt')
  check(excerpt&&excerpt.scrollWidth>excerpt.clientWidth,'Long line scrolls horizontally')
  check(excerpt?.closest('[data-source-line]').getBoundingClientRect().height<150,
    'Long line keeps a compact row height')
  find('#spec [data-column-line="81"]').click()
  await wait(()=>find('dialog[aria-label="原文の列表示"][open] [data-next]:not(:disabled)'),'column loaded')
  const dialog=find('dialog[aria-label="原文の列表示"]')
  dialog.querySelector('[data-next]').click()
  await wait(()=>dialog.querySelector('input').value==='4097','next column')
  check(dialog.querySelector('pre').textContent==='x'.repeat(4096),'Next column contains original text')
  dialog.querySelector('[data-prev]').click()
  await wait(()=>dialog.querySelector('input').value==='1','previous column')
  check(dialog.querySelector('[data-prev]').disabled,'Previous column stops at start')
  dialog.querySelector('[data-close]').click()
}catch(error){checks.push({check:error.message,passed:false})}
const snapshot=await (await fetch('/api/snapshot')).json()
await fetch('/__probe/result',{method:'POST',headers:{'Content-Type':'application/json'},
  body:JSON.stringify({checks,passed:checks.every(c=>c.passed),viewport:[innerWidth,innerHeight],snapshotId:snapshot.snapshotId})})
