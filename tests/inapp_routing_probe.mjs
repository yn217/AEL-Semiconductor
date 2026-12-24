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
  await waitFor(()=>find('#jump')?.value&&find('#ai-open')&&find('#task-dialog'),'task feature ready')
  find('#ai-open').click()
  await waitFor(()=>find('#task-dialog')?.open&&!find('[data-plan]')?.disabled,'task dialog')
  find('[data-plan]').click()
  await waitFor(()=>find('[data-assignments] details summary'),'file routing summary')
  const details=find('[data-assignments] details')
  details.open=true
  check(!!details.querySelector('select option'),'File selector contains planned RTL')
  check(/MODEL-B|ASTRA/.test(details.textContent),'Assigned provider is shown')
  check(/bytes/.test(details.textContent),'Assigned byte count is shown')
  check(!!find('[data-assignments] table'),'Provider totals are shown')
  passed=true
}catch(error){checks.push({check:error.message,passed:false})}
const snapshot=await (await fetch('/api/snapshot')).json()
await fetch('/__probe/result',{method:'POST',headers:{'Content-Type':'application/json'},
  body:JSON.stringify({scope:'Local planning-only provider fixture',checks,passed,
    snapshotId:snapshot.snapshotId,viewport:[innerWidth,innerHeight]})})
