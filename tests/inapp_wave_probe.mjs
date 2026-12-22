const checks=[]
const find=s=>document.querySelector(s)
async function waitFor(test,label){
  const end=performance.now()+30000
  while(performance.now()<end){if(test())return;await new Promise(r=>setTimeout(r,50))}
  throw Error('Timeout: '+label)
}
function check(ok,label){checks.push({check:label,passed:!!ok});if(!ok)throw Error(label)}
let passed=false
try{
  await waitFor(()=>[...document.querySelectorAll('header button')].find(b=>b.textContent==='波形 VCD'),'wave button')
  ;[...document.querySelectorAll('header button')].find(b=>b.textContent==='波形 VCD').click()
  await waitFor(()=>find('.wave-panel')?.open,'wave panel initialization')
  const panel=find('.wave-panel')
  const inPanel=s=>panel.querySelector(s)
  await waitFor(()=>[...inPanel('[data-file]').options].some(o=>o.value==='ART-PROBE-WAVE'),'VCD file')
  inPanel('[data-file]').value='ART-PROBE-WAVE'
  inPanel('[data-file]').dispatchEvent(new Event('change'))
  await waitFor(()=>inPanel('[data-signals] input'),'signal list')
  inPanel('[data-signals] input').click()
  await waitFor(()=>!inPanel('[data-next-change]').disabled,'wave changes')
  await waitFor(()=>inPanel('canvas').style.width,'wave canvas')
  const canvas=inPanel('canvas'), viewport=canvas.parentElement.parentElement
  check(parseFloat(canvas.style.width)===Math.max(480,viewport.clientWidth||700),'Wave canvas fits scroll viewport')
  inPanel('[data-next-change]').click()
  await waitFor(()=>inPanel('[data-tick]').value==='0','first observed tick')
  check(inPanel('[data-tick]').value==='0','First observed tick')
  inPanel('[data-next-change]').click()
  await waitFor(()=>inPanel('[data-tick]').value==='5','next change tick')
  check(inPanel('[data-tick]').value==='5','Next change tick')
  check(inPanel('[data-cursor]').textContent.includes('=1'),'Cursor value at tick 5')
  inPanel('[data-tick]').value='7'
  inPanel('[data-cursor-form]').requestSubmit()
  check(inPanel('[data-cursor]').textContent.includes('=1'),'Manual tick value')
  const busChoice=[...panel.querySelectorAll('[data-signals] label')]
    .find(label=>label.textContent.includes('data_bus')).querySelector('input')
  busChoice.click()
  await waitFor(()=>inPanel('[data-cursor]').textContent.includes('data_bus[3:0]='),'Cursor after adding signal')
  check(inPanel('[data-tick]').value==='7','Adding signal preserves cursor')
  const removeBus=[...panel.querySelectorAll('[data-chosen] button')].find(b=>b.textContent.includes('data_bus'))
  removeBus.click()
  await waitFor(()=>inPanel('[data-tick]').value==='7','Cursor after removing signal')
  check(inPanel('[data-tick]').value==='7','Removing signal preserves cursor')
  inPanel('[data-prev-change]').click()
  await waitFor(()=>inPanel('[data-tick]').value==='5','previous change tick')
  check(inPanel('[data-tick]').value==='5','Previous change tick')
  const originalEnd=inPanel('[data-end]').value
  inPanel('[data-zoom]').click()
  check(BigInt(inPanel('[data-end]').value)-BigInt(inPanel('[data-start]').value)<BigInt(originalEnd),
    'Zoom narrows window')
  check(!inPanel('[data-later]').disabled,'Later window available')
  inPanel('[data-later]').click()
  check(inPanel('[data-later]').disabled,'Pan clamps to final tick')
  inPanel('[data-earlier]').click()
  check(!inPanel('[data-earlier]').disabled||inPanel('[data-start]').value==='0','Earlier window available')
  inPanel('[data-start]').value='0';inPanel('[data-end]').value=originalEnd
  inPanel('[data-window]').requestSubmit()
  await waitFor(()=>inPanel('[data-links] button'),'Wave links after window change')
  await waitFor(()=>inPanel('[data-signals] input:nth-of-type(1)')&&
    inPanel('[data-signals]').textContent.includes('data_bus'),'Bus signal')
  const busLabel=[...panel.querySelectorAll('[data-signals] label')].find(l=>l.textContent.includes('data_bus'))
  busLabel.querySelector('input').click()
  await waitFor(()=>inPanel('[data-links]').textContent.includes('data_bus'),'Bus loaded')
  inPanel('[data-tick]').value='0';inPanel('[data-cursor-form]').requestSubmit()
  inPanel('[data-radix]').value='signed';inPanel('[data-radix]').dispatchEvent(new Event('change'))
  check(inPanel('[data-cursor]').textContent.includes('data_bus[3:0]=-1'),'Signed bus value')
  inPanel('[data-tick]').value='10';inPanel('[data-cursor-form]').requestSubmit()
  check(inPanel('[data-cursor]').textContent.includes('data_bus[3:0]=bxxx1'),'Unknown bus bits preserved')
  const sliceInput=[...panel.querySelectorAll('[data-chosen] input')]
    .find(input=>input.getAttribute('aria-label')?.includes('data_bus'))
  sliceInput.value='[2:1]'
  sliceInput.nextElementSibling.click()
  check(inPanel('[data-cursor]').textContent.includes('data_bus[2:1]=bxx'),'Selected bits preserve unknowns')
  inPanel('[data-links] button').click()
  await waitFor(()=>find('#source-search[open] [data-results] button'),'RTL search results')
  const search=find('#source-search')
  await waitFor(()=>[...search.querySelectorAll('[data-results] button')]
    .some(b=>b.textContent.includes('assign rd_accept')),'RTL assignment')
  const assignment=[...search.querySelectorAll('[data-results] button')]
    .find(b=>b.textContent.includes('assign rd_accept'))
  assignment.nextElementSibling.click()
  await waitFor(()=>!panel.open&&!search.open,'return to workbench')
  await waitFor(()=>find('#status button[data-id^="REQ-"]')||
    find('#jump')?.value==='REQ-FIFO-002','linked requirements')
  const owner=find('#status button[data-id^="REQ-"]')
  if(owner){
    const id=owner.dataset.id
    owner.click()
    await waitFor(()=>find('#jump')?.value===id,'selected requirement')
  }
  check(true,'Wave signal opens RTL trace to requirement')
  ;[...document.querySelectorAll('header button')].find(b=>b.textContent==='波形 VCD').click()
  await waitFor(()=>inPanel('[data-requirement-context] button'),'Selected requirement source')
  check(inPanel('[data-requirement-context]').textContent.includes('REQ-FIFO-002'),
    'Wave context shows selected requirement')
  inPanel('[data-requirement-context] button').click()
  await waitFor(()=>!panel.open,'Specification source jump')
  check(true,'Wave context opens specification source')
  passed=true
}catch(error){
  checks.push({check:error.message,passed:false})
  checks.push({check:'Diagnostic '+JSON.stringify({notice:find('#notice')?.textContent,
    status:find('#status')?.textContent,headers:[...document.querySelectorAll('header button')]
      .map(b=>b.textContent).slice(-20)}).slice(0,2000),passed:false})
}
const snapshot=await (await fetch('/api/snapshot')).json()
await fetch('/__probe/result',{method:'POST',headers:{'Content-Type':'application/json'},
  body:JSON.stringify({checks,passed,viewport:[innerWidth,innerHeight],snapshotId:snapshot.snapshotId})})
