const checks=[]
const find=s=>document.querySelector(s)
async function wait(test,label){
  const end=performance.now()+30000
  while(performance.now()<end){
    if(test())return
    await new Promise(r=>setTimeout(r,50))
  }
  throw Error('Timeout: '+label)
}
function check(value,label){
  checks.push({check:label,passed:!!value})
  if(!value)throw Error(label)
}
try{
  await wait(()=>find('#jump option[value="REQ-FIFO-003"]')&&find('#rtl [data-source-line]'),'requirements ready')
  find('#jump').value='REQ-FIFO-003'
  find('#jump').dispatchEvent(new Event('change',{bubbles:true}))
  await wait(()=>find('#candidate-preview')&&!find('#candidate-preview').hidden,'candidate preview')
  find('#candidate-preview').click()
  await wait(()=>find('#rtl mark.primary-link')&&find('#rtl .row[data-linked] mark:not(.primary-link)'),
    'primary and secondary RTL ranges')
  check(true,'Primary and secondary RTL ranges are rendered separately')
  await wait(()=>find('#code-minimap-toggle')&&!find('#code-minimap-toggle').disabled&&find('#rtl [data-source-line]'),'RTL ready')
  if(!find('#rtl').getClientRects().length&&find('#mobile-split')?.getAttribute('aria-pressed')!=='true')find('#mobile-split')?.click()
  find('#code-minimap-toggle').click()
  await wait(()=>Number(find('.code-minimap canvas')?.getAttribute('aria-valuemax'))>1000&&find('.code-minimap small')?.textContent.includes('全体'),'global overview')
  const canvas=find('.code-minimap canvas'), last=Number(canvas.getAttribute('aria-valuemax'))
  check(canvas.getAttribute('aria-disabled')==='false','Global overview loaded')
  await wait(()=>/区画 [1-9]/.test(canvas.getAttribute('aria-description')||''),'linked ranges')
  check(true,'Selected links appear in global overview')
  await wait(()=>find('#links [data-id="ANC-RTL-WR-PTR"]'),'pointer link')
  find('#links [data-id="ANC-RTL-WR-PTR"]').click()
  await wait(()=>find('#rtl [data-source-line="38"] mark.primary-link'),'explicit primary range')
  check(true,'Explicit link becomes primary range')
  canvas.dispatchEvent(new KeyboardEvent('keydown',{key:'End',bubbles:true}))
  await wait(()=>find('#rtl [data-source-line="'+last+'"]'),'last source line')
  check(!!find('#rtl [data-source-line="'+last+'"]'),'Global keyboard jump reaches last line')
  canvas.dispatchEvent(new KeyboardEvent('keydown',{key:'Home',bubbles:true}))
  await wait(()=>find('#rtl [data-source-line="1"]'),'first source line')
  check(!!find('#rtl [data-source-line="1"]'),'Global keyboard jump reaches first line')
}catch(error){checks.push({check:String(error.message),passed:false})}
let snapshotId=null
try{snapshotId=(await (await fetch('/api/snapshot')).json()).snapshotId}catch{}
await fetch('/__probe/result',{method:'POST',headers:{'Content-Type':'application/json'},
  body:JSON.stringify({scope:'Global RTL minimap',checks,passed:checks.every(c=>c.passed),viewport:[innerWidth,innerHeight],snapshotId})})
