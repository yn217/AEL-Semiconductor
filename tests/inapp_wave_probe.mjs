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
  const panel=find('.wave-panel')
  const inPanel=s=>panel.querySelector(s)
  await waitFor(()=>[...inPanel('[data-file]').options].some(o=>o.value==='ART-PROBE-WAVE'),'VCD file')
  inPanel('[data-file]').value='ART-PROBE-WAVE'
  inPanel('[data-file]').dispatchEvent(new Event('change'))
  await waitFor(()=>inPanel('[data-signals] input'),'signal list')
  inPanel('[data-signals] input').click()
  await waitFor(()=>!inPanel('[data-next-change]').disabled,'wave changes')
  inPanel('[data-next-change]').click()
  check(inPanel('[data-tick]').value==='0','First observed tick')
  inPanel('[data-next-change]').click()
  check(inPanel('[data-tick]').value==='5','Next change tick')
  check(inPanel('[data-cursor]').textContent.includes('=1'),'Cursor value at tick 5')
  inPanel('[data-tick]').value='7'
  inPanel('[data-cursor-form]').requestSubmit()
  check(inPanel('[data-cursor]').textContent.includes('=1'),'Manual tick value')
  inPanel('[data-prev-change]').click()
  check(inPanel('[data-tick]').value==='5','Previous change tick')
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
